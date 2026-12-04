// An English sentence inside a JS string literal must not yield a table
// (for example one named "for") -- none of these are SQL, but each one
// syntactically matches "CREATE/ALTER TABLE <identifier>" the same way a
// real DDL statement would.
var msg1 = "You can create table for later use once the import finishes";
var msg2 = "We create table if the migration has not already run";
var msg3 = "Please alter table not before the maintenance window opens";
var msg4 = "The report will create table exists already in some cases";
var msg5 = "Ask support to create table to be named after the release";
var msg6 = "You may alter table and drop it once done";
var msg7 = "You could create table or view it depending on the mode";
var msg8 = "We usually create table in production after staging passes";
var msg9 = "This flag means create table is optional for dry runs";
