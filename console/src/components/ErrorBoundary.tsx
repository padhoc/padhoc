import { Button } from "@/components/ui/button";
import * as React from "react";

interface State {
  error: Error | null;
}

/** Last-resort boundary so a render error shows a message instead of a blank page. */
export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("Unhandled render error", error, info.componentStack);
  }

  render(): React.ReactNode {
    if (this.state.error) {
      return (
        <div className="mx-auto max-w-lg p-8">
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-5 text-sm text-red-900">
            <p className="font-semibold">Something went wrong in the console.</p>
            <p className="mt-1 break-words font-mono text-xs text-red-800">{this.state.error.message}</p>
            <div className="mt-4 flex gap-2">
              <Button size="sm" onClick={() => window.location.reload()}>
                Reload
              </Button>
              <Button size="sm" variant="outline" onClick={() => window.location.assign("/")}>
                Go home
              </Button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
