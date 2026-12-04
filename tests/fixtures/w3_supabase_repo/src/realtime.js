import { supabase } from '../lib/supabaseClient';

// Inline-chain style, on a table this repo's own migration defines.
export function watchOrders(cb) {
  return supabase
    .channel('orders-watch')
    .on('postgres_changes', { event: '*', schema: 'public', table: 'orders' }, cb);
}

// Bound-variable style, on a table with no migration in this repo at all --
// it lives only in the Supabase dashboard.
export function watchNotifications(cb) {
  const ch = supabase.channel('notifications-watch');
  ch.on('postgres_changes', { event: 'INSERT', schema: 'public', table: 'notifications' }, cb);
  return ch;
}
