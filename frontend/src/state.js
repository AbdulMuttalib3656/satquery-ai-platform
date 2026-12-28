export function createMockState() {
  return {
    status: "ready",
    lowConfidence: false,
    error: null,
    report: null,
  };
}

export function setLowConfidenceState(state, value) {
  state.lowConfidence = value;
  return state;
}

export function setErrorState(state, message) {
  state.error = message;
  return state;
}

export function setReportState(state, report) {
  state.report = report;
  return state;
}
