import { Component, type ErrorInfo, type ReactNode } from "react";
import { RotateCw, XCircle } from "lucide-react";
import { routeHref } from "../hooks/useHashRoute";

type Props = { children: ReactNode };
type State = { error: Error | null };

/**
 * Keeps a page that fails to render from blanking the app: the navigation stays, and the
 * person can try the page again or leave it. Give it a `key` per route so that going
 * elsewhere starts clean.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page">
        <div className="notice notice--error load-error" role="alert">
          <XCircle size={16} aria-hidden />
          <span className="load-error__message">
            This page stopped working. Your tasks keep running; only this screen failed.
          </span>
          <button
            type="button"
            className="btn load-error__retry"
            onClick={() => this.setState({ error: null })}
          >
            <RotateCw size={14} aria-hidden /> Try again
          </button>
          <a className="btn load-error__retry" href={routeHref.newTask}>
            Go to New task
          </a>
        </div>
        <details className="output">
          <summary>Technical details</summary>
          <pre className="code-block">{this.state.error.message}</pre>
        </details>
      </div>
    );
  }
}
