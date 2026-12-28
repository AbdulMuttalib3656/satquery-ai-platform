export const mockHealth = { status: "ok" };

export const mockReady = {
  status: "ready",
  models: [
    { name: "geochat", status: "ready", version: "mock-v1" },
    { name: "change_adapter", status: "ready", version: "mock-v1" },
    { name: "optical_sar_fusion", status: "ready", version: "mock-v1" },
  ],
  tools: [
    { name: "mock_specialist", version: "mock-v1" },
    { name: "evidence_aggregator", version: "mock-v1" },
  ],
};

export function createMockJobAccepted(jobId = "job_0001") {
  return {
    job_id: jobId,
    status: "accepted",
    api_version: "v1",
  };
}

export function createMockJobResult(jobId = "job_0001") {
  return {
    job_id: jobId,
    status: "completed",
    api_version: "v1",
    result: {
      task: "change_vqa",
      answer:
        "The main change is a likely land-cover transition between the two dates, with the strongest differences concentrated in the central crop area.",
      confidence: {
        score: 0.91,
        level: "high",
        factors: ["input_quality", "spatial_consistency", "model_confidence"],
      },
      evidence: [
        {
          evidence_id: "ev_01",
          type: "bbox",
          geometry: {
            type: "Polygon",
            coordinates: [[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8], [0.2, 0.2]]],
          },
          label: "Changed agricultural area",
          source_tool: "change_adapter",
          confidence: 0.92,
          safe_display: { crs: "EPSG:4326" },
        },
      ],
      visual_outputs: [],
      execution_trace: [
        {
          sequence: 1,
          timestamp: "2026-09-25T00:00:00Z",
          stage: "input_validation",
          status: "success",
          tool: "validator",
          model: "mock_validation",
          duration_ms: 15,
          safe_parameters: { image_count: 2, task: "change_vqa" },
          output_summary: "Validated request structure and image count.",
        },
        {
          sequence: 2,
          timestamp: "2026-09-25T00:00:00Z",
          stage: "tool_selected",
          status: "success",
          tool: "change_adapter",
          model: "geochat",
          duration_ms: 30,
          safe_parameters: { task: "change_vqa" },
          output_summary: "Selected change specialist.",
        },
      ],
    },
    errors: [],
  };
}

export function createMockReport(jobId = "job_0001") {
  return {
    job_id: jobId,
    query: "What changed between these two dates?",
    selected_task: "change_vqa",
    model_name: "geochat",
    safe_parameters: { task: "change_vqa", include_report: true },
    answer:
      "The main change is a likely land-cover transition between the two dates, with the strongest differences concentrated in the central crop area.",
    confidence: {
      score: 0.91,
      level: "high",
      factors: ["input_quality", "spatial_consistency", "model_confidence"],
    },
    evidence: [
      {
        evidence_id: "ev_01",
        type: "bbox",
        geometry: {
          type: "Polygon",
          coordinates: [[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8], [0.2, 0.2]]],
        },
        label: "Changed agricultural area",
        source_tool: "change_adapter",
        confidence: 0.92,
        safe_display: { crs: "EPSG:4326" },
      },
    ],
    visual_outputs: [],
    execution_trace: [],
    evaluation_disclaimer: "This report is generated for deterministic mock evaluation only.",
  };
}
