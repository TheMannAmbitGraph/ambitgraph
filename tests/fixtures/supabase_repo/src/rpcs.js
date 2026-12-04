import { supabase } from '../lib/supabaseClient';

export async function ordersFor(userId) {
  const { data } = await supabase.rpc('recent_orders', { uid: userId });
  return data;
}

export async function metric() {
  const { data } = await supabase.rpc('unknown_metric');
  return data;
}
