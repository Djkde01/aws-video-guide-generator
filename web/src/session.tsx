import { createContext, useCallback, useContext, useEffect, useState } from "react";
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

/** Reads one path once. Its error holds the server's message. */
export function useLoaded<T>(path: string): { data: T | null; error: string } {
  const api = useApi();
  const [state, setState] = useState<{ path: string; data: T | null; error: string }>({
    path,
    data: null,
    error: "",
  });

  useEffect(() => {
    let active = true;
    api<T>(path).then(
      (data) => active && setState({ path, data, error: "" }),
      (failure: Error) => active && setState({ path, data: null, error: failure.message }),
    );
    return () => {
      active = false;
    };
  }, [api, path]);

  return state.path === path ? state : { data: null, error: "" };
}
