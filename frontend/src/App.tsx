
import { useCallback, useEffect, useState } from "react";
import "./App.css";
import Documents from "./components/Documents";
import Chat from "./components/Chat";
import { getStatistics, type DocumentStatistics } from "./services/api";
type Page = "Dashboard" | "Documents" | "AI Assistant" | "Study Tools";

function App() {
  const [activePage, setActivePage] = useState<Page>("Dashboard");
  const [statistics, setStatistics] = useState<DocumentStatistics>({
    documents: 0,
    questions: 0,
    chunks: 0,
  });
  const [statisticsLoading, setStatisticsLoading] = useState(true);
  const [statisticsError, setStatisticsError] = useState("");

  const refreshStatistics = useCallback(async () => {
    try {
      setStatistics(await getStatistics());
      setStatisticsError("");
    } catch (error) {
      setStatisticsError(
        error instanceof Error ? error.message : "Could not load statistics.",
      );
    } finally {
      setStatisticsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getStatistics()
      .then((value) => {
        if (active) {
          setStatistics(value);
          setStatisticsError("");
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setStatisticsError(
            error instanceof Error ? error.message : "Could not load statistics.",
          );
        }
      })
      .finally(() => {
        if (active) setStatisticsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <img
            className="brand-logo"
            src="/documindlogo-Photoroom.png"
            alt="DocuMind — Upload, Ask, Learn"
          />
        </div>

        <div className="nav-section">
          <p className="nav-label">WORKSPACE</p>

          {(["Dashboard", "Documents", "AI Assistant", "Study Tools"] as Page[]).map(
            (page, index) => {
              const icons = ["▦", "▤", "✧", "☷"];

              return (
                <button
                  key={page}
                  className={`nav-item ${activePage === page ? "active" : ""}`}
                  onClick={() => setActivePage(page)}
                >
                  {icons[index]} {page}
                </button>
              );
            }
          )}
        </div>

        <div className="sidebar-bottom">
          <div className="local-status">
            <span className="status-dot"></span>
            <div>
              <strong>Local AI Active</strong>
              <small>Powered by Ollama</small>
            </div>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <span className="breadcrumb">
            Workspace / {activePage}
          </span>

          <div className="profile">
            <div className="avatar">A</div>
            <span>My Workspace</span>
          </div>
        </header>

        <section className="content">
          {activePage === "Dashboard" && (
            <>
              <div className="welcome">
                <div>
                  <p className="eyebrow">YOUR PERSONAL KNOWLEDGE SPACE</p>
                  <h1>Good evening.</h1>
                  <p className="subtitle">
                    Your documents, organized and ready to understand.
                  </p>
                </div>
                <div className="welcome-icon">✧</div>
              </div>

              <div className="section-heading">
                <div>
                  <h2>Overview</h2>
                  <p>Your document workspace at a glance.</p>
                </div>
              </div>

              {statisticsError && (
                <div className="status-message error" role="alert">
                  {statisticsError}
                </div>
              )}

              <div className="stats-grid">
                <div className="stat-card">
                  <span className="stat-icon">▤</span>
                  <p>Documents</p>
                  <h3>{statisticsLoading ? "…" : statistics.documents}</h3>
                  <small>Uploaded documents</small>
                </div>

                <div className="stat-card">
                  <span className="stat-icon">✧</span>
                  <p>AI Questions</p>
                  <h3>{statisticsLoading ? "…" : statistics.questions}</h3>
                  <small>Questions answered</small>
                </div>

                <div className="stat-card">
                  <span className="stat-icon">◈</span>
                  <p>Knowledge Chunks</p>
                  <h3>{statisticsLoading ? "…" : statistics.chunks}</h3>
                  <small>Indexed text sections</small>
                </div>
              </div>

              <div className="section-heading">
                <div>
                  <h2>Get started</h2>
                  <p>Choose what you want to do next.</p>
                </div>
              </div>

              <div className="actions-grid">
                <div
                  className="action-card"
                  onClick={() => setActivePage("Documents")}
                >
                  <div className="action-icon">＋</div>
                  <h3>Upload documents</h3>
                  <p>Add PDF, Word, or text files to your knowledge base.</p>
                  <span>Explore documents →</span>
                </div>

                <div
                  className="action-card"
                  onClick={() => setActivePage("AI Assistant")}
                >
                  <div className="action-icon">✧</div>
                  <h3>Ask your documents</h3>
                  <p>Get answers using information from your uploaded files.</p>
                  <span>Open AI assistant →</span>
                </div>

                <div
                  className="action-card"
                  onClick={() => setActivePage("Study Tools")}
                >
                  <div className="action-icon">☷</div>
                  <h3>Study smarter</h3>
                  <p>Prepare summaries and practice questions from your notes.</p>
                  <span>Explore study tools →</span>
                </div>
              </div>

              <footer>
                DocuMind · Private, local AI document assistant
              </footer>
            </>
          )}

          {activePage === "Documents" && (
            <Documents onDataChanged={refreshStatistics} />
          )}

          {activePage === "AI Assistant" && (
            <Chat onAnswered={refreshStatistics} />
          )}

          {activePage === "Study Tools" && (
            <div>
              <h2>Study Tools</h2>
              <p className="subtitle">We'll build your study tools next.</p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

export default App;
