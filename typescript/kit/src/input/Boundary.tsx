import { Component, type ReactNode } from "react";
import "../kit.css";

interface Props {
  what: string;
  children: ReactNode;
}

export class Boundary extends Component<Props, { failed: string | null }> {
  override state = { failed: null as string | null };

  static getDerivedStateFromError(error: unknown) {
    return { failed: error instanceof Error ? error.message : String(error) };
  }

  override render() {
    if (this.state.failed === null) {
      return this.props.children;
    }
    return (
      <div className="k-root k-broken" role="alert">
        <strong>{this.props.what} could not be shown.</strong>
        <span>The data held something this page does not understand: {this.state.failed}</span>
        <button type="button" className="k-button" data-kind="secondary" onClick={() => this.setState({ failed: null })}>
          Try again
        </button>
      </div>
    );
  }
}
