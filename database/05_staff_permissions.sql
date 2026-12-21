BEGIN;
GRANT INSERT ON coworking_hub.resource_outages, coworking_hub.tariff_versions TO coworking_app;
GRANT UPDATE (ends_at) ON coworking_hub.resource_outages TO coworking_app;
COMMIT;
