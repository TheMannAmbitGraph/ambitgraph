import { supabase } from '../lib/supabaseClient';

export async function listProfiles() {
  const { data, error } = await supabase
    .from('profiles')
    .select('id, full_name');
  if (error) throw error;
  return data;
}

export async function addProfile(row) {
  const { error } = await supabase.from('profiles').insert(row);
  if (error) throw error;
}
