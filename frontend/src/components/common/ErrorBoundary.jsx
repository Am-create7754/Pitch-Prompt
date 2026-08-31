import { Component } from 'react'
import './states.css'

/** Phase 11 requirement 57: one failed component (e.g. a chart given a malformed
 * spec) must not destroy the whole analysis page -- catches, logs to the console
 * (dev-visible, never a secret), and shows a recoverable state. */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error, info) {
    // eslint-disable-next-line no-console
    console.error('IPL Intelligence UI error boundary caught:', error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="state state-error">
          <p className="state-title">Something on this page didn't render correctly.</p>
          <button className="btn-secondary" onClick={() => this.setState({ hasError: false })}>
            Try again
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
