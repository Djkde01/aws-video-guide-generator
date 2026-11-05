import { useCallback, useMemo, useState, useSyncExternalStore } from "react";
import { CodeForm } from "./CodeForm";
import { HomePage } from "./home/HomePage";
import { PlayerPage } from "./player/PlayerPage";
import { readStoredCode, SessionContext, storeCode } from "./session";
import { ProgressPage } from "./upload/ProgressPage";
import { UploadPage } from "./upload/UploadPage";

function subscribeToHash(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

function Page({ route }: { route: string }) {
  const generation = /^#\/generations\/([0-9a-f]{32})$/.exec(route);
  if (generation) return <ProgressPage key={generation[1]} generationId={generation[1]} />;
  const video = /^#\/videos\/([0-9a-f]{32}-\d+)$/.exec(route);
  if (video) return <PlayerPage key={video[1]} videoId={video[1]} />;
  if (route === "#/new") return <UploadPage />;
  return <HomePage />;
}

export function App() {
  const route = useSyncExternalStore(
    subscribeToHash,
    () => window.location.hash,
    () => "",
  );
  const [code, setCode] = useState(readStoredCode);
  const changeCode = useCallback((next: string) => {
    storeCode(next);
    setCode(next);
  }, []);
  const session = useMemo(() => ({ code, signOut: () => changeCode("") }), [code, changeCode]);

  return (
    <>
      <header>
        <h1>
          <a href="#/">Video Guide</a>
        </h1>
      </header>
      <main>
        {code ? (
          <SessionContext.Provider value={session}>
            <Page route={route} />
          </SessionContext.Provider>
        ) : (
          <CodeForm onAccepted={changeCode} />
        )}
      </main>
    </>
  );
}
