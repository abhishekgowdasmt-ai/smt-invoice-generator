-- Forward migration 020 — ETS monthly packages + vehicle maintenance log.
--
-- Extends ets_contracts with commercial package fields.
-- Adds vehicle_maintenance_logs for service / repair history.
--
-- Apply as a superuser, with ON_ERROR_STOP, to disposable smt_revision8_test
-- first. Do not apply to smt_dev or production without separate approval.
\set ON_ERROR_STOP on
BEGIN;

ALTER TABLE public.ets_contracts
    ADD COLUMN IF NOT EXISTS monthly_package_amount numeric(12, 2)
        CHECK (monthly_package_amount IS NULL OR monthly_package_amount >= 0),
    ADD COLUMN IF NOT EXISTS driver_monthly_pay numeric(12, 2)
        CHECK (driver_monthly_pay IS NULL OR driver_monthly_pay >= 0),
    ADD COLUMN IF NOT EXISTS vehicle_count integer
        CHECK (vehicle_count IS NULL OR vehicle_count >= 0),
    ADD COLUMN IF NOT EXISTS notes text;

COMMENT ON COLUMN public.ets_contracts.monthly_package_amount IS
    'Monthly package billed to the corporate client for this ETS route/contract.';
COMMENT ON COLUMN public.ets_contracts.driver_monthly_pay IS
    'Monthly amount payable to drivers for this ETS contract.';

CREATE TABLE IF NOT EXISTS public.vehicle_maintenance_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    vehicle_id uuid NOT NULL REFERENCES public.vehicles(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES public.branches(id),
    service_date date NOT NULL DEFAULT CURRENT_DATE,
    category text NOT NULL
        CHECK (category IN (
            'service', 'repair', 'tyre', 'battery', 'insurance',
            'fitness', 'permit', 'cleaning', 'other'
        )),
    description text NOT NULL,
    cost numeric(12, 2)
        CHECK (cost IS NULL OR cost >= 0),
    odometer_km numeric(10, 1)
        CHECK (odometer_km IS NULL OR odometer_km >= 0),
    next_due_date date,
    vendor_name text,
    created_by uuid REFERENCES public.users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT vehicle_maintenance_description_not_blank
        CHECK (btrim(description) <> ''),
    CONSTRAINT vehicle_maintenance_due_after_service
        CHECK (next_due_date IS NULL OR next_due_date >= service_date)
);

CREATE INDEX IF NOT EXISTS vehicle_maintenance_vehicle_idx
    ON public.vehicle_maintenance_logs (vehicle_id, service_date DESC);
CREATE INDEX IF NOT EXISTS vehicle_maintenance_branch_due_idx
    ON public.vehicle_maintenance_logs (branch_id, next_due_date);
CREATE INDEX IF NOT EXISTS vehicle_maintenance_category_idx
    ON public.vehicle_maintenance_logs (category, service_date DESC);

ALTER TABLE public.vehicle_maintenance_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vehicle_maintenance_logs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vehicle_maintenance_staff ON public.vehicle_maintenance_logs;
CREATE POLICY vehicle_maintenance_staff ON public.vehicle_maintenance_logs
    FOR ALL TO smt_owner, smt_staff
    USING (staff_can_branch(branch_id))
    WITH CHECK (staff_can_branch(branch_id));

GRANT SELECT, INSERT, UPDATE, DELETE ON public.vehicle_maintenance_logs
    TO smt_owner, smt_staff;

COMMIT;
