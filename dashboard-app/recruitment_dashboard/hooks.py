app_name = "recruitment_dashboard"
app_title = "Recruitment Dashboard"
app_publisher = "Recruitment Dashboard"
app_description = "Recruitment application review extension for Frappe HRMS"

fixtures = ["Custom Field"]

has_permission = {
    "File": "recruitment_dashboard.permissions.ingest_file_permission",
}

permission_query_conditions = {
    "File": "recruitment_dashboard.permissions.ingest_file_query_conditions",
}
