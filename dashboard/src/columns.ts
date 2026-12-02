// Keep the first view focused; every stored field remains available in Columns.
export const defaultColumns: Record<string, string[]> = {
  dim_date: ['date', 'day_name', 'month_name', 'quarter', 'year', 'is_weekend'],
  dim_building: ['name', 'address', 'room_count', 'occupied_rooms', 'available_rooms', 'occupancy_rate'],
  dim_room: ['room_number', 'floor', 'status', 'monthly_rate', 'size_sqm', 'capacity'],
  dim_tenant: ['full_name', 'email', 'phone', 'role', 'monthly_rent', 'assignment_status', 'outstanding_bill_count'],
  dim_lease: ['move_in_date', 'lease_end_date', 'status', 'is_active', 'is_open_ended', 'lease_days'],
  fact_assignment: ['monthly_rent', 'move_in', 'lease_end', 'status', 'tenure_days'],
  fact_billing: ['bill_type', 'billing_period', 'due_date', 'total_amount', 'amount_paid', 'balance', 'status'],
  fact_payment: ['payment_date', 'amount', 'reference_note', 'correction_count', 'is_corrected'],
  fact_payment_correction: ['reason', 'created_at', 'previous_values', 'corrected_values', 'json_valid'],
  fact_inquiry: ['full_name', 'email', 'preferred_room', 'move_in_date', 'status', 'created_at'],
  fact_tenant_request: ['subject', 'kind', 'priority', 'status', 'created_at', 'resolution_days'],
  fact_occupancy_event: ['event_type', 'details', 'created_at', 'json_valid'],
  fact_notification: ['title', 'kind', 'is_read', 'created_at'],
};
