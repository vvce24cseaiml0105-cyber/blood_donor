-- =====================================================================
--  Online Blood Donor Finder - ready-made reports
--  Open in MySQL Workbench (File > Open SQL Script) and run any query
--  (Ctrl+Enter on the line). Database used by the app: see DB_NAME in .env
-- =====================================================================
USE blood_donor_finder_v2;

-- 1. Units of blood each donor has given (recorded and verified)
SELECT donor_code, full_name, blood_group, city, donations_logged,
       units_recorded, units_verified, last_donation
FROM v_donor_units
ORDER BY units_verified DESC, units_recorded DESC;

-- 2. Units of blood LEFT, per blood group (not issued, not expired)
SELECT * FROM v_blood_stock_by_group ORDER BY blood_group;

-- 3. Units left per hospital and blood group, with units expiring within 7 days
SELECT hospital_name, blood_group, units_available, expiring_in_7_days, units_issued, units_expired
FROM v_blood_stock
ORDER BY hospital_name, blood_group;

-- 4. Units given (issued) to each emergency request
SELECT r.id AS request_id, r.patient_name, r.blood_group, r.hospital_name, r.status,
       COUNT(u.id) AS units_issued
FROM blood_requests r
LEFT JOIN blood_units u ON u.issued_request_id = r.id
GROUP BY r.id, r.patient_name, r.blood_group, r.hospital_name, r.status
ORDER BY r.id;

-- 5. Every login / logout / failed login (donors, donor finders, admins)
SELECT created_at, event, role, full_name, email, ip_address
FROM v_login_history
ORDER BY id DESC;

-- 6. Login counts per person
SELECT email, role, full_name,
       SUM(event = 'login')        AS logins,
       SUM(event = 'logout')       AS logouts,
       SUM(event = 'failed_login') AS failed_logins,
       MAX(created_at)             AS last_activity
FROM v_login_history
GROUP BY email, role, full_name
ORDER BY last_activity DESC;

-- 7. Each donation: who gave, where, for whom, and whether it was verified
SELECT dn.id, dn.donor_code, d.full_name, dn.blood_group, dn.units, dn.donation_date,
       dn.hospital_name, dn.request_id, r.patient_name, dn.status, dn.verified_at
FROM donations dn
LEFT JOIN donors d ON d.id = dn.donor_id
LEFT JOIN blood_requests r ON r.id = dn.request_id
ORDER BY dn.id DESC;

-- 8. All donors and all donor finders
SELECT 'donor' AS type, d.full_name, d.blood_group, d.city, d.phone, u.email, u.created_at, u.last_login_at
FROM donors d JOIN users u ON u.id = d.user_id
UNION ALL
SELECT 'finder', f.full_name, NULL, f.city, f.phone, u.email, u.created_at, u.last_login_at
FROM finders f JOIN users u ON u.id = f.user_id
ORDER BY created_at DESC;

-- 9. Full tamper-evident activity log (public + private entries)
SELECT id, created_at, event_type, actor_role, summary, is_public, LEFT(entry_hash, 12) AS fingerprint
FROM activity_log
ORDER BY id DESC;

-- 10. Each emergency request: units needed, received, still needed, awaiting verification
SELECT request_id, patient_name, blood_group, hospital_name, status,
       units_needed, units_from_donations, units_from_stock, units_received,
       units_still_needed, units_pending_verification
FROM v_request_units
ORDER BY request_id;

-- 11. When each hospital last confirmed its stock (contact the ones that are stale)
SELECT hospital_name, last_confirmed, confirmed_by, units_total,
       TIMESTAMPDIFF(HOUR, last_confirmed, NOW()) AS hours_since_confirmed
FROM v_hospital_last_checkin
ORDER BY last_confirmed;

-- 12. Every stock update a hospital has made
SELECT created_at, hospital_name, confirmed_by, units_total, changes
FROM stock_checkins
ORDER BY id DESC;
