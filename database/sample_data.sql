-- =====================================================================
--  SAMPLE / TEST DATA ONLY  -  NOT REAL PEOPLE
--  Every record below is fictional demo data. Rows are flagged with
--  is_test_data = 1 and are shown in the UI with a "Test data" badge.
--  Emails use the reserved example.com domain, phone numbers are dummies.
--  All sample donor accounts share the test password:  Donor@123
--  Load with: flask --app app init-db --seed
--  Remove before going live: DELETE FROM users WHERE email LIKE 'test.donor%@example.com'
-- =====================================================================

USE blood_donor_finder;

INSERT IGNORE INTO users (email, password_hash, role) VALUES
('test.donor01@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor02@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor03@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor04@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor05@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor06@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor07@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor08@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor09@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor10@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor11@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor12@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor13@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor14@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor15@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor'),
('test.donor16@example.com', 'scrypt:32768:8:1$vsdbtZOIbNewDOSu$7aeb5501f20e163118f943e4769de6f2db1d4cfb1124d98da08377f26172fe9043092d8efe5450cf304bb6fd8c33352d13b04ed22a757ec7c140cbcdef0ea399', 'donor');

INSERT IGNORE INTO donors (user_id, full_name, age, gender, blood_group, phone, city, availability, share_contact, last_donation_date, total_donations, is_test_data)
SELECT id, 'Test Donor Arjun',   27, 'Male',   'O+',  '9000000001', 'Mysuru', 'Available',   1, DATE_SUB(CURDATE(), INTERVAL 140 DAY), 6, 1 FROM users WHERE email = 'test.donor01@example.com'
UNION ALL SELECT id, 'Test Donor Meera',   31, 'Female', 'A+',  '9000000002', 'Mysuru', 'Available',   1, DATE_SUB(CURDATE(), INTERVAL 200 DAY), 3, 1 FROM users WHERE email = 'test.donor02@example.com'
UNION ALL SELECT id, 'Test Donor Rahul',   24, 'Male',   'B+',  '9000000003', 'Mysuru',    'Available',   1, NULL, 0, 1 FROM users WHERE email = 'test.donor03@example.com'
UNION ALL SELECT id, 'Test Donor Kavya',   29, 'Female', 'O-',  '9000000004', 'Mysuru',    'Unavailable', 1, DATE_SUB(CURDATE(), INTERVAL 30 DAY), 8, 1 FROM users WHERE email = 'test.donor04@example.com'
UNION ALL SELECT id, 'Test Donor Vikram',  35, 'Male',   'AB+', '9000000005', 'Nanjangud',    'Available',   1, DATE_SUB(CURDATE(), INTERVAL 400 DAY), 11, 1 FROM users WHERE email = 'test.donor05@example.com'
UNION ALL SELECT id, 'Test Donor Sneha',   22, 'Female', 'A-',  '9000000006', 'Nanjangud',    'Available',   0, NULL, 0, 1 FROM users WHERE email = 'test.donor06@example.com'
UNION ALL SELECT id, 'Test Donor Imran',   40, 'Male',   'B-',  '9000000007', 'K.R. Nagar',     'Available',   1, DATE_SUB(CURDATE(), INTERVAL 95 DAY), 14, 1 FROM users WHERE email = 'test.donor07@example.com'
UNION ALL SELECT id, 'Test Donor Priya',   26, 'Female', 'O+',  '9000000008', 'K.R. Nagar',     'Available',   1, DATE_SUB(CURDATE(), INTERVAL 180 DAY), 2, 1 FROM users WHERE email = 'test.donor08@example.com'
UNION ALL SELECT id, 'Test Donor Karthik', 33, 'Male',   'AB-', '9000000009', 'Periyapatna',   'Unavailable', 1, DATE_SUB(CURDATE(), INTERVAL 20 DAY), 5, 1 FROM users WHERE email = 'test.donor09@example.com'
UNION ALL SELECT id, 'Test Donor Ananya',  28, 'Female', 'B+',  '9000000010', 'Periyapatna',   'Available',   1, NULL, 1, 1 FROM users WHERE email = 'test.donor10@example.com'
UNION ALL SELECT id, 'Test Donor Rohan',   30, 'Male',   'A+',  '9000000011', 'T. Narasipura', 'Available',   1, DATE_SUB(CURDATE(), INTERVAL 120 DAY), 4, 1 FROM users WHERE email = 'test.donor11@example.com'
UNION ALL SELECT id, 'Test Donor Fatima',  37, 'Female', 'O+',  '9000000012', 'T. Narasipura', 'Available',   1, DATE_SUB(CURDATE(), INTERVAL 300 DAY), 9, 1 FROM users WHERE email = 'test.donor12@example.com'
UNION ALL SELECT id, 'Test Donor Aditya',  45, 'Male',   'O-',  '9000000013', 'Hunsur',      'Available',   1, DATE_SUB(CURDATE(), INTERVAL 150 DAY), 20, 1 FROM users WHERE email = 'test.donor13@example.com'
UNION ALL SELECT id, 'Test Donor Divya',   23, 'Female', 'AB+', '9000000014', 'Hunsur',      'Available',   1, NULL, 0, 1 FROM users WHERE email = 'test.donor14@example.com'
UNION ALL SELECT id, 'Test Donor Sanjay',  50, 'Male',   'B+',  '9000000015', 'H.D. Kote',   'Unavailable', 0, DATE_SUB(CURDATE(), INTERVAL 45 DAY), 17, 1 FROM users WHERE email = 'test.donor15@example.com'
UNION ALL SELECT id, 'Test Donor Nisha',   34, 'Female', 'A+',  '9000000016', 'Mysuru', 'Available',   1, DATE_SUB(CURDATE(), INTERVAL 220 DAY), 7, 1 FROM users WHERE email = 'test.donor16@example.com';

-- Sample emergency requests (fictional, left Unverified to show the review workflow)
INSERT INTO blood_requests (patient_name, blood_group, hospital_name, city, contact_number, required_date, urgency, additional_info, status, is_test_data)
SELECT 'Test Patient A', 'O-', 'K.R. Hospital (Mysore Medical College)', 'Mysuru', '9000000101', DATE_ADD(CURDATE(), INTERVAL 1 DAY), 'Critical', 'TEST DATA - demo request for evaluation purposes.', 'Unverified', 1
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM blood_requests WHERE patient_name = 'Test Patient A' AND is_test_data = 1);

INSERT INTO blood_requests (patient_name, blood_group, hospital_name, city, contact_number, required_date, urgency, additional_info, status, is_test_data)
SELECT 'Test Patient B', 'B+', 'JSS Hospital', 'Mysuru', '9000000102', DATE_ADD(CURDATE(), INTERVAL 3 DAY), 'High', 'TEST DATA - two units needed for a scheduled surgery.', 'Unverified', 1
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM blood_requests WHERE patient_name = 'Test Patient B' AND is_test_data = 1);

INSERT INTO blood_requests (patient_name, blood_group, hospital_name, city, contact_number, required_date, urgency, additional_info, status, is_test_data)
SELECT 'Test Patient C', 'A+', 'Apollo BGS Hospitals', 'Mysuru', '9000000103', DATE_ADD(CURDATE(), INTERVAL 6 DAY), 'Moderate', 'TEST DATA - platelet donors preferred.', 'Unverified', 1
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM blood_requests WHERE patient_name = 'Test Patient C' AND is_test_data = 1);
