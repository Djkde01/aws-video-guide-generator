import { useCallback, useMemo, useState, useSyncExternalStore } from "react";
import { CodeForm } from "./CodeForm";
import { HomePage } from "./home/HomePage";
import { Icon } from "./Icon";
import { PlayerPage } from "./player/PlayerPage";
import { readStoredCode, SessionContext, storeCode, useOnline } from "./session";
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
  // A code that stops working mid-use means it changed, so the form says why the viewer is back.
  const [ended, setEnded] = useState(false);
  const online = useOnline();
  const changeCode = useCallback((next: string) => {
    storeCode(next);
    setCode(next);
  }, []);
  const accept = useCallback(
    (next: string) => {
      setEnded(false);
      changeCode(next);
    },
    [changeCode],
  );
  const session = useMemo(
    () => ({
      code,
      signOut: () => {
        setEnded(true);
        changeCode("");
      },
    }),
    [code, changeCode],
  );

  return (
    <>
      <header className="site-header">
        <div className="site-header-inner">
          <h1>
            <a href="#/">
              <Icon name="clapperboard" className="logo" />
              Video Guide
            </a>
          </h1>
          <p className="tagline">Documents into narrated videos · on AWS</p>
        </div>
      </header>
      {!online && (
        <div role="alert" className="offline-banner">
          <p className="offline-banner-inner">
            <Icon name="wifi-off" />
            You are offline. Videos and uploads need the internet; this page reconnects on its own.
          </p>
        </div>
      )}
      <main>
        {code ? (
          <SessionContext.Provider value={session}>
            <Page route={route} />
          </SessionContext.Provider>
        ) : (
          <CodeForm onAccepted={accept} ended={ended} />
        )}
      </main>
    </>
  );
}
