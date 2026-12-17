import { Component, type ErrorInfo, type ReactNode } from "react";

/** Catches rendering errors so one broken widget never blanks the whole application. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Unhandled UI error", error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="mx-auto my-10 max-w-lg rounded-xl border border-red-200 bg-red-50 p-6 text-red-900">
        <h2 className="text-base font-semibold">This page could not be displayed</h2>
        <p className="mt-1 text-sm">An unexpected error occurred while showing this page. Your saved work is not affected.</p>
        <p className="mt-2 break-words font-mono text-xs text-red-700">{this.state.error.message}</p>
        <div className="mt-4 flex gap-3 text-sm">
          <button type="button" className="font-medium underline" onClick={() => this.setState({ error: null })}>Try again</button>
          <button type="button" className="font-medium underline" onClick={() => window.location.reload()}>Reload</button>
        </div>
      </div>
    );
  }
}
