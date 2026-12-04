import { createClient } from "@supabase/supabase-js";
const supabase = createClient(url, key);

supabase.channel("room1").on("postgres_changes", { event: "INSERT", table: "messages" }, handleInsert).subscribe();
supabase.channel("room2").on("postgres_changes", { event: "*", schema: "public", table: "orders" }, handleOrders).subscribe();

const channel3 = supabase.channel("room3");
channel3.on("postgres_changes", { event: "DELETE", table: "profiles" }, handleDelete);

supabase.channel("room4").on("postgres_changes", { event: "*", table: tableName }, handleDynamic);

supabase.channel("room5").on("presence", { event: "sync" }, handlePresence);

supabase.channel("room6").on("postgres_changes", { event: "INSERT" }, handleWholeSchema);

// A whole-schema filter (no `table:` key) whose CALLBACK body
// builds an object that happens to have a `table:`-shaped key -- must
// draw NOTHING (no fact, no disclosure): the callback is not the filter.
supabase.channel("room7").on("postgres_changes", { event: "*", schema: "public" },
  (payload) => {
    const row = { table: "audit_log", data: payload };
    persist(row);
  }).subscribe();

// A chained multi-.on() subscription on one channel -- the
// common "INSERT/UPDATE/DELETE on one channel" idiom. All THREE must
// be read, not just the first.
supabase.channel("room8")
  .on("postgres_changes", { event: "INSERT", table: "widgets" }, a)
  .on("postgres_changes", { event: "UPDATE", table: "widgets" }, b)
  .on("postgres_changes", { event: "DELETE", table: "gadgets" }, c)
  .subscribe();

// The bound-variable form ALSO chained (`ch.on(...).on(...)`) --
// the second link has no identifier receiver, so it takes the same walk.
const channel9 = supabase.channel("room9");
channel9.on("postgres_changes", { event: "INSERT", table: "carts" }, d)
  .on("postgres_changes", { event: "DELETE", table: "checkouts" }, e);
