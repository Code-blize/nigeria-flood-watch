report["retrieval_request_configuration"] = {
    "dataset_short_name": "cems-glofas-historical",
    "system_version_requested": "version_4_0",
    "hydrological_model": "lisflood",
    "product_type": "consolidated",
    "timespan": "time_mean",
    "variable": "average_river_discharge_in_the_last_24_hours"
}

report["grib_version_interpretation"] = {
    "explicit_glofas_release_label_found_in_audited_keys": False,
    "interpretation": (
        "The audited GRIB fields do not independently identify "
        "the GloFAS system release."
    )
}