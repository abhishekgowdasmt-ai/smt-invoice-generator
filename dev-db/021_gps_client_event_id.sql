-- Forward-only migration 021: idempotent GPS uploads from the driver app.
-- Apply only after owner review. Do not apply to smt_dev or production without
-- the required separate authorization.
\set ON_ERROR_STOP on
BEGIN;

ALTER TABLE public.gps_positions
    ADD COLUMN IF NOT EXISTS client_event_id uuid;

CREATE UNIQUE INDEX IF NOT EXISTS gps_by_session_client_event_uq
    ON public.gps_positions (trip_session_id, client_event_id)
    WHERE client_event_id IS NOT NULL;

COMMENT ON COLUMN public.gps_positions.client_event_id IS
    'Client-generated UUID used to safely retry offline driver GPS samples.';

COMMIT;
