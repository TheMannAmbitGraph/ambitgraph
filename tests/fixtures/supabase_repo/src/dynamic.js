import { supabase } from '../lib/supabaseClient';

export async function anyTable(table) {
  const { data } = await supabase.from(`${table}`).select('*');
  return data;
}
