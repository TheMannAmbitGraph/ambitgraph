# Rotates the nightly backup archive for the primary database and verifies
# the checksum of each rotated file before it is uploaded to cold storage.
# Older archives past the retention window are removed once the newest copy
# has been verified successfully, and a summary line is appended to the
# operations log.
