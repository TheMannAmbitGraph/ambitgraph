import { supabase } from './client';
const a = supabase.from(`${name}`).select('*');
const b = supabase.from(tableName).select('*');
const c = supabase.from('pre' + suffix).select('*');
const d = supabase.rpc(fnName);
const e = supabase.storage.from(bucketVar).upload(x);
