package canary

deny contains msg if {
    input.error_rate_pct > data.thresholds.max_error_rate_pct
    msg := sprintf("Error rate %.1f%% is above maximum %.1f%%", [input.error_rate_pct, data.thresholds.max_error_rate_pct])
}

deny contains msg if {
    input.p99_latency_ms > data.thresholds.max_p99_latency_ms
    msg := sprintf("P99 latency %.1fms is above maximum %.1fms", [input.p99_latency_ms, data.thresholds.max_p99_latency_ms])
}
