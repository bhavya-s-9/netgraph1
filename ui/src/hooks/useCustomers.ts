// Customer + service loaders. LIVE Iter 4 endpoints:
//   GET /tmf629/customerManagement/v4/customer
//   GET /tmf638/serviceInventoryManagement/v4/service?customer_id=

import { useCallback, useEffect, useState } from "react";

import { twinAPI } from "../lib/api";
import type { Customer, CustomerService } from "../lib/types";

export interface CustomersState {
  customers: Customer[];
  loading: boolean;
  error: Error | null;
  refresh: () => void;
}

export function useCustomers(): CustomersState {
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    twinAPI
      .listCustomers(500)
      .then((rows) => {
        if (cancelled) return;
        setCustomers(rows);
        setError(null);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  return { customers, loading, error, refresh };
}

export interface CustomerServicesState {
  services: CustomerService[];
  loading: boolean;
  error: Error | null;
}

export function useCustomerServices(
  customerId: string | null,
): CustomerServicesState {
  const [services, setServices] = useState<CustomerService[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    if (!customerId) {
      setServices([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    twinAPI
      .listServices({ customer_id: customerId, limit: 500 })
      .then((rows) => {
        if (cancelled) return;
        setServices(rows);
        setError(null);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [customerId]);

  return { services, loading, error };
}
