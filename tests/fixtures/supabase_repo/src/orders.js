import { supabase } from '../lib/supabaseClient';

export async function recentOrders() {
  const { data } = await supabase.from('orders').select('*');
  return data;
}
