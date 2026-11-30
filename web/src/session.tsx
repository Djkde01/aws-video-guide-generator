import { createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { ApiFailure, apiRequest } from "./api";

interface Session {
  code: string;
  signOut: () => void;
}

export const SessionContext = createContext<Session>({ code: "", signOut: () => {} });

const STORAGE_KEY = "video-guide-access-code";

// Storage can be blocked. The code then lasts until a reload, and nothing else changes.
export function readStoredCode(): string {
  try {
    return sessionStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function storeCode(code: string): void {
  try {
    if (code) sessionStorage.setItem(STORAGE_KEY, code);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // See readStoredCode.
  }
}

export function useSession(): Session {
  return useContext(SessionContext);
}

/** Calls the API with the session's code, and returns to the code form if it stops working. */
export function useApi() {
  const { code, signOut } = useSession();
  return useCallback(
    async <T,>(path: string, body?: unknown): Promise<T> => {
      try {
        return await apiRequest<T>(code, path, body);
      } catch (error) {
        if (error instanceof ApiFailure && error.status === 401) signOut();
        throw error;
      }
    },
    [code, signOut],
  );
}

interface Loaded<T> {
  data: T | null;
  failure: ApiFailure | null;
  /** Reads the path again, keeping what is on screen until the answer. */
  reload: () => void;
}

/** Reads one path. After a failure it reads again on its own once the browser is back online. */
export function useLoaded<T>(path: string): Loaded<T> {
  const api = useApi();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ path: string; data: T | null; failure: ApiFailure | null }>({
    path,
    data: null,
    failure: null,
  });
  const reload = useCallback(() => {
    setState((previous) => ({ ...previous, failure: null }));
    setAttempt((count) => count + 1);
  }, []);

  useEffect(() => {
    let active = true;
    api<T>(path).then(
      (data) => active && setState({ path, data, failure: null }),
      (failure: unknown) =>
        active &&
        setState((previous) => ({
          path,
          data: previous.path === path ? previous.data : null,
          failure: failure instanceof ApiFailure ? failure : new ApiFailure(0, ""),
        })),
    );
    return () => {
      active = false;
    };
  }, [api, path, attempt]);

  const failed = state.path === path && state.failure !== null;
  useEffect(() => {
    if (!failed) return;
    window.addEventListener("online", reload);
    return () => window.removeEventListener("online", reload);
  }, [failed, reload]);

  return state.path === path ? { data: state.data, failure: state.failure, reload } : { data: null, failure: null, reload };
}

function subscribeToConnection(listener: () => void) {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

/** Whether the browser says it is online; true when rendered outside a browser. */
export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribeToConnection,
    () => navigator.onLine,
    () => true,
  );
}
