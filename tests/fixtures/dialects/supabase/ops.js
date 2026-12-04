import { supabase } from './client';
const a = supabase.from('t_sel').select('*');
const b = supabase.from('t_ins').insert({});
const c = supabase.from('t_ups').upsert({});
const d = supabase.from('t_upd').update({});
const e = supabase.from('t_del').delete();
const f = supabase.from('t_none');
