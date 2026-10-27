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
        <div className="flex min-h-screen items-center justify-center p-6">
          <div
            role="alert"
            className="w-full max-w-md rounded-2xl border bg-background p-6 text-sm shadow-md"
          >
            <p className="text-base font-semibold">Something went wrong in the console.</p>
            <p className="mt-2 break-words rounded-lg bg-muted px-3 py-2 font-mono text-xs text-muted-foreground">
              {this.state.error.message}
            </p>
            <div className="mt-5 flex gap-2">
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
