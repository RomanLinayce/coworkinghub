BEGIN;

GRANT USAGE ON SCHEMA public
TO coworking_app;

GRANT SELECT, INSERT, UPDATE, DELETE
ON public.django_session
TO coworking_app;

COMMIT;