
import { useState } from "react";
import { askDocuments, type AskResponse } from "../services/api";

interface Message {
  role: "user" | "assistant";
  content: string;
  sources?: AskResponse["sources"];
}

interface ChatProps {
  onAnswered: () => Promise<void>;
}

function Chat({ onAnswered }: ChatProps) {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "Hello! I'm DocuMind, your personal AI document assistant. Ask me anything about your uploaded documents.",
    },
  ]);

  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSend() {
    const query = question.trim();

    if (!query || loading) return;

    setMessages((previous) => [
      ...previous,
      { role: "user", content: query },
    ]);

    setQuestion("");
    setLoading(true);
    setError("");

    try {
      const response = await askDocuments(query);

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          content: response.answer,
          sources: response.sources,
        },
      ]);
      await onAnswered();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Something went wrong."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="chat-page">
      <div className="section-heading">
        <div>
          <h2>AI Assistant</h2>
          <p>Ask questions and get answers from your documents.</p>
        </div>
        <span className="chat-model">Qwen 2.5 · Local AI</span>
      </div>

      <div className="chat-container">
        <div className="chat-messages">
          {messages.map((message, index) => (
            <div
              key={index}
              className={`message ${message.role}`}
            >
              <div className="message-avatar">
                {message.role === "assistant" ? "D" : "A"}
              </div>

              <div className="message-content">
                <strong>
                  {message.role === "assistant" ? "DocuMind" : "You"}
                </strong>

                <p>{message.content}</p>

                {message.sources && message.sources.length > 0 && (
                  <div className="message-sources">
                    <strong>Sources</strong>

                    {message.sources.map((source, sourceIndex) => (
                      <div key={sourceIndex} className="source-item">
                        <span>▤</span>
                        <span>{source.filename}</span>

                        {source.page_number !== null && (
                          <small>Page {source.page_number}</small>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="message assistant">
              <div className="message-avatar">D</div>
              <div className="message-content">
                <strong>DocuMind</strong>
                <p className="typing">Searching your documents and generating an answer...</p>
              </div>
            </div>
          )}

          {error && <div className="chat-error">{error}</div>}
        </div>

        <div className="chat-input-area">
          <textarea
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                handleSend();
              }
            }}
            placeholder="Ask something about your documents..."
            rows={2}
          />

          <button
            className="send-button"
            onClick={handleSend}
            disabled={loading || !question.trim()}
          >
            {loading ? "Thinking..." : "Send ↑"}
          </button>
        </div>

        <p className="chat-disclaimer">
          DocuMind answers using information retrieved from your uploaded documents.
        </p>
      </div>
    </div>
  );
}

export default Chat;
