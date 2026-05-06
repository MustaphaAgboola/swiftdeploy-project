package infrastructure

deny contains msg if {
    input.disk_free_gb < data.thresholds.min_disk_free_gb
    msg := sprintf("Disk free %.1fGB is below minimum %.1fGB", [input.disk_free_gb, data.thresholds.min_disk_free_gb])
}

deny contains msg if {
    input.cpu_load > data.thresholds.max_cpu_load
    msg := sprintf("CPU load %.1f is above maximum %.1f", [input.cpu_load, data.thresholds.max_cpu_load])
}
