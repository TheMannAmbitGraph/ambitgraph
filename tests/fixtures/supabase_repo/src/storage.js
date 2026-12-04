import { supabase } from '../lib/supabaseClient';

export async function upload(file) {
  const { error } = await supabase.storage.from('avatars').upload(file.name, file);
  if (error) throw error;
}
