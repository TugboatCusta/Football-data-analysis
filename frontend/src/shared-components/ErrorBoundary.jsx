import { Component } from "react";
import { onLink } from "../helpers/nav.js";

// Catches a crash while drawing anything inside it and shows a short message in its place, so one
// broken section can't blank the app. React only offers this as a class component.
// page: full-page message (the top bar and footer sit outside and survive)
// panel: draw the message as its own panel, for sections that are panels themselves
// resetKey: when it changes (another player, tab or season), try drawing again
export default class ErrorBoundary extends Component {
  state = { failed: false, key: this.props.resetKey };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  static getDerivedStateFromProps(props, state) {
    return props.resetKey !== state.key ? { failed: false, key: props.resetKey } : null;
  }

  componentDidCatch(error, info) {
    // the details stay in the console for debugging; visitors only see the plain message
    console.error(`[${this.props.page ? "page" : this.props.label ?? "section"}]`, error, info.componentStack);
  }

  retry = () => this.setState({ failed: false });

  render() {
    if (!this.state.failed) return this.props.children;
    if (this.props.page) {
      return (
        <main id="main" className="crash-page">
          <h1>This page couldn’t be shown</h1>
          <p>Something went wrong while drawing it. Try again, or go back to the home page.</p>
          <div>
            <button className="retry" onClick={this.retry}>Try again</button>
            <a className="crash-home" href="/" onClick={onLink}>Home page</a>
          </div>
        </main>
      );
    }
    return (
      <div className={this.props.panel ? "crash mx-panel mx-pad" : "crash"} role="alert">
        <p>{this.props.label ? `The ${this.props.label} couldn’t be shown.` : "This section couldn’t be shown."}</p>
        <button className="retry" onClick={this.retry}>Try again</button>
      </div>
    );
  }
}
