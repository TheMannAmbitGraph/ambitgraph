import { supabase } from './client';
const a = await supabase
  .from('spread')
  .select('*')
const b = other.select('nope')
