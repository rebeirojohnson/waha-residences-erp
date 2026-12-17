import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

type Health = {
  status: "ok" | "unhealthy";
  database: "connected" | "unavailable";
};

function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    fetch("/api/health/", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Health check failed");
        setHealth((await response.json()) as Health);
      })
      .catch((requestError: unknown) => {
        if (requestError instanceof DOMException && requestError.name === "AbortError") return;
        setError(true);
      });

    return () => controller.abort();
  }, []);

  return (
    <main className="shell">
      <section className="card" aria-labelledby="page-title">
        <p className="eyebrow">Waha Residences</p>
        <h1 id="page-title">ERP foundation is ready.</h1>
        <p className="intro">
          The React interface is served by Nginx and connected to the Django API.
        </p>
        <div className={`status ${health ? "connected" : error ? "failed" : "checking"}`} role="status">
          <span className="indicator" aria-hidden="true" />
          {health
            ? `API online · PostgreSQL ${health.database}`
            : error
              ? "API health check failed"
              : "Checking API and database…"}
        </div>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
