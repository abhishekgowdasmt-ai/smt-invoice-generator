-- Staff-entered monthly ETS amounts and explicit allocations of actual costs.
-- Apply only after owner approval for the named target. Requires 009 and 020.
\set ON_ERROR_STOP on
BEGIN;
CREATE TABLE public.ets_month_entries (
    contract_id uuid NOT NULL REFERENCES public.ets_contracts(id),
    month_start date NOT NULL CHECK (extract(day FROM month_start) = 1),
    revenue numeric(12,2) NOT NULL CHECK (revenue >= 0),
    driver_pay numeric(12,2) NOT NULL CHECK (driver_pay >= 0),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    PRIMARY KEY (contract_id, month_start)
);
CREATE TABLE public.ets_cost_allocations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_id uuid NOT NULL REFERENCES public.ets_contracts(id),
    maintenance_id uuid REFERENCES public.vehicle_maintenance_logs(id),
    expense_id uuid REFERENCES public.expenses(id),
    amount numeric(12,2) NOT NULL CHECK (amount >= 0),
    CHECK (num_nonnulls(maintenance_id, expense_id) = 1),
    UNIQUE (maintenance_id, contract_id),
    UNIQUE (expense_id, contract_id)
);
ALTER TABLE public.ets_month_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ets_month_entries FORCE ROW LEVEL SECURITY;
ALTER TABLE public.ets_cost_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ets_cost_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY ets_month_staff ON public.ets_month_entries TO smt_owner, smt_staff
    USING (EXISTS (SELECT 1 FROM public.ets_contracts c WHERE c.id = contract_id AND staff_can_branch(c.branch_id)));
CREATE POLICY ets_allocation_staff ON public.ets_cost_allocations TO smt_owner, smt_staff
    USING (EXISTS (SELECT 1 FROM public.ets_contracts c WHERE c.id = contract_id AND staff_can_branch(c.branch_id))
           AND (EXISTS (SELECT 1 FROM public.vehicle_maintenance_logs m WHERE m.id = maintenance_id)
             OR EXISTS (SELECT 1 FROM public.expenses e WHERE e.id = expense_id)))
    WITH CHECK (EXISTS (
        SELECT 1 FROM public.ets_contracts c
        WHERE c.id = contract_id AND staff_can_branch(c.branch_id) AND (
            EXISTS (SELECT 1 FROM public.vehicle_maintenance_logs m WHERE m.id = maintenance_id
                    AND m.branch_id = c.branch_id)
         OR EXISTS (SELECT 1 FROM public.expenses e WHERE e.id = expense_id
                    AND e.branch_id = c.branch_id AND (e.company_id IS NULL OR e.company_id = c.company_id))
        )
    ));
GRANT SELECT, INSERT, UPDATE (revenue, driver_pay, reason) ON public.ets_month_entries TO smt_owner, smt_staff;
GRANT SELECT, INSERT, UPDATE (amount) ON public.ets_cost_allocations TO smt_owner, smt_staff;
COMMIT;
