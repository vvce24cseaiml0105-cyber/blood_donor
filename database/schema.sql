-- =====================================================================
--  Online Blood Donor Finder - MySQL 8.0 schema
--  Database : blood_donor_finder
--  Tables   : users, donors, admin, blood_requests
--  Run with : flask --app app init-db          (recommended)
--         or: mysql -u root -p < database/schema.sql
-- =====================================================================

CREATE DATABASE IF NOT EXISTS blood_donor_finder
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE blood_donor_finder;

-- ---------------------------------------------------------------------
-- users : login accounts for donors and administrators
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
  id             INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  email          VARCHAR(120)  NOT NULL,
  password_hash  VARCHAR(255)  NOT NULL,
  role           ENUM('donor','admin','finder','hospital') NOT NULL DEFAULT 'donor',
  is_active      TINYINT(1)    NOT NULL DEFAULT 1,
  last_login_at  DATETIME      NULL,
  created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_users_email UNIQUE (email),
  CONSTRAINT chk_users_email CHECK (email LIKE '%_@_%._%'),
  CONSTRAINT chk_users_active CHECK (is_active IN (0, 1)),
  INDEX idx_users_role (role)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- donors : donor profile, one-to-one with a users row
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS donors (
  id                  INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  user_id             INT UNSIGNED  NOT NULL,
  full_name           VARCHAR(100)  NOT NULL,
  age                 TINYINT UNSIGNED NOT NULL,
  gender              ENUM('Male','Female','Other') NOT NULL,
  blood_group         ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  phone               VARCHAR(15)   NOT NULL,
  city                VARCHAR(60)   NOT NULL,
  availability        ENUM('Available','Unavailable') NOT NULL DEFAULT 'Available',
  share_contact       TINYINT(1)    NOT NULL DEFAULT 1,
  last_donation_date  DATE          NULL,
  total_donations     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_test_data        TINYINT(1)    NOT NULL DEFAULT 0,
  created_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_donors_user UNIQUE (user_id),
  CONSTRAINT fk_donors_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT chk_donors_age   CHECK (age BETWEEN 18 AND 65),
  CONSTRAINT chk_donors_phone CHECK (REGEXP_LIKE(phone, '^[+]?[0-9]{10,14}$')),
  CONSTRAINT chk_donors_name  CHECK (CHAR_LENGTH(TRIM(full_name)) >= 2),
  CONSTRAINT chk_donors_city  CHECK (CHAR_LENGTH(TRIM(city)) >= 2),
  -- composite index that serves the main search (blood group + city + availability)
  INDEX idx_donors_search (blood_group, city, availability),
  INDEX idx_donors_city (city),
  INDEX idx_donors_availability (availability),
  INDEX idx_donors_created (created_at)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- admin : administrator profile, one-to-one with a users row (role=admin)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     INT UNSIGNED NOT NULL,
  full_name   VARCHAR(100) NOT NULL,
  -- the owner is the top account: everything an admin can do, plus managing admins
  is_owner    TINYINT(1)   NOT NULL DEFAULT 0,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_admin_user UNIQUE (user_id),
  CONSTRAINT fk_admin_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- blood_requests : user-submitted emergency requests (unverified by default)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blood_requests (
  id               INT UNSIGNED NOT NULL AUTO_INCREMENT,
  patient_name     VARCHAR(100) NOT NULL,
  blood_group      ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  hospital_name    VARCHAR(150) NOT NULL,
  city             VARCHAR(60)  NOT NULL,
  contact_number   VARCHAR(15)  NOT NULL,
  required_date    DATE         NOT NULL,
  urgency          ENUM('Critical','High','Moderate') NOT NULL DEFAULT 'High',
  units_needed     TINYINT UNSIGNED NOT NULL DEFAULT 1,
  component        ENUM('Whole Blood','Packed Red Blood Cells','Platelets','Fresh Frozen Plasma','Cryoprecipitate') NOT NULL DEFAULT 'Whole Blood',
  additional_info  VARCHAR(500) NULL,
  status           ENUM('Unverified','Verified','Fulfilled','Rejected') NOT NULL DEFAULT 'Unverified',
  submitted_by     INT UNSIGNED NULL,
  verified_by      INT UNSIGNED NULL,
  verified_at      DATETIME     NULL,
  is_test_data     TINYINT(1)   NOT NULL DEFAULT 0,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT fk_requests_user FOREIGN KEY (submitted_by)
    REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_requests_admin FOREIGN KEY (verified_by)
    REFERENCES admin (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_requests_phone CHECK (REGEXP_LIKE(contact_number, '^[+]?[0-9]{10,14}$')),
  CONSTRAINT chk_requests_patient CHECK (CHAR_LENGTH(TRIM(patient_name)) >= 2),
  INDEX idx_requests_status (status, required_date),
  INDEX idx_requests_search (blood_group, city),
  INDEX idx_requests_created (created_at)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- donations : every donation a donor records - where, when, and for whom.
-- Kept after a donor deletes their account (donor_id becomes NULL) so the
-- public record stays complete. Pending until an admin / blood bank verifies.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS donations (
  id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
  donor_id       INT UNSIGNED NULL,
  donor_code     VARCHAR(12)  NOT NULL,
  blood_group    ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  donation_date  DATE         NOT NULL,
  hospital_name  VARCHAR(150) NOT NULL,
  request_id     INT UNSIGNED NULL,
  units          TINYINT UNSIGNED NOT NULL DEFAULT 1,
  -- donor's last-donation date before this one, restored if this donation is rejected
  previous_last_donation DATE NULL,
  status         ENUM('Pending','Verified','Rejected') NOT NULL DEFAULT 'Pending',
  verified_by    INT UNSIGNED NULL,
  -- who reviewed it: an admin or a hospital staff account (user id, no FK so history is kept)
  verified_by_user INT UNSIGNED NULL,
  verified_by_name VARCHAR(150) NULL,
  verified_at    DATETIME     NULL,
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT fk_donations_donor FOREIGN KEY (donor_id)
    REFERENCES donors (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_donations_request FOREIGN KEY (request_id)
    REFERENCES blood_requests (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_donations_admin FOREIGN KEY (verified_by)
    REFERENCES admin (id) ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_donations_status (status, created_at),
  INDEX idx_donations_donor (donor_id, donation_date)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- activity_log : append-only, tamper-evident audit trail.
-- Each row stores the SHA-256 hash of the previous row, so editing or
-- deleting any past entry breaks the chain (checked on the Live page).
-- `is_public` rows appear in the public live feed; others (logins etc.)
-- are visible only to the user concerned and administrators.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_log (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  created_at     DATETIME     NOT NULL,
  event_type     VARCHAR(40)  NOT NULL,
  actor_user_id  INT UNSIGNED NULL,
  actor_role     VARCHAR(10)  NULL,
  subject        VARCHAR(40)  NULL,
  summary        VARCHAR(255) NOT NULL,
  is_public      TINYINT(1)   NOT NULL DEFAULT 0,
  prev_hash      CHAR(64)     NOT NULL,
  entry_hash     CHAR(64)     NOT NULL,
  PRIMARY KEY (id),
  INDEX idx_activity_public (is_public, id),
  INDEX idx_activity_actor (actor_user_id, id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- finders : people looking for blood ("donor finders"). They log in to see
-- consenting donors' contact details and to track their emergency requests.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS finders (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     INT UNSIGNED NOT NULL,
  full_name   VARCHAR(100) NOT NULL,
  phone       VARCHAR(15)  NOT NULL,
  city        VARCHAR(60)  NOT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_finders_user UNIQUE (user_id),
  CONSTRAINT fk_finders_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT chk_finders_phone CHECK (REGEXP_LIKE(phone, '^[+]?[0-9]{10,14}$'))
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- login_history : every login, logout and failed login (donors, finders,
-- admins). user_id has no foreign key, so history survives account deletion.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS login_history (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     INT UNSIGNED NULL,
  email       VARCHAR(120) NOT NULL,
  role        VARCHAR(10)  NULL,
  event       ENUM('login','logout','failed_login') NOT NULL,
  ip_address  VARCHAR(45)  NULL,
  user_agent  VARCHAR(255) NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  INDEX idx_login_user (user_id, created_at),
  INDEX idx_login_event (event, created_at)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- blood_units : one row per unit of blood (≈350-450 ml). A verified donation
-- adds a unit; admins can also enter existing hospital stock. Whole blood
-- keeps about 35 days, so a unit past `expires_on` no longer counts as stock.
-- Units left = status 'Available' AND expires_on >= today.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blood_units (
  id                 INT UNSIGNED NOT NULL AUTO_INCREMENT,
  blood_group        ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  -- shelf life: whole blood 35 d, packed red cells 42 d, platelets 5 d, plasma / cryo 1 year
  component          ENUM('Whole Blood','Packed Red Blood Cells','Platelets','Fresh Frozen Plasma','Cryoprecipitate') NOT NULL DEFAULT 'Whole Blood',
  hospital_name      VARCHAR(150) NOT NULL,
  source             ENUM('Donation','Stock entry') NOT NULL,
  donation_id        INT UNSIGNED NULL,
  collected_on       DATE         NOT NULL,
  expires_on         DATE         NOT NULL,
  status             ENUM('Available','Issued','Discarded') NOT NULL DEFAULT 'Available',
  issued_request_id  INT UNSIGNED NULL,
  issued_at          DATETIME     NULL,
  is_demo            TINYINT(1)   NOT NULL DEFAULT 0,
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT fk_units_donation FOREIGN KEY (donation_id)
    REFERENCES donations (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_units_request FOREIGN KEY (issued_request_id)
    REFERENCES blood_requests (id) ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_units_stock (status, blood_group, expires_on),
  INDEX idx_units_hospital (hospital_name, status)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- hospital_staff : blood-bank staff accounts, one hospital each. They keep
-- their hospital's stock up to date and verify donations made there.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hospital_staff (
  id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id        INT UNSIGNED NOT NULL,
  hospital_name  VARCHAR(150) NOT NULL,
  staff_name     VARCHAR(100) NOT NULL,
  phone          VARCHAR(15)  NOT NULL,
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_staff_user UNIQUE (user_id),
  CONSTRAINT fk_staff_user FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  INDEX idx_staff_hospital (hospital_name)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- stock_checkins : each time a hospital confirms or updates its stock.
-- The latest row per hospital is shown publicly as "stock last confirmed".
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stock_checkins (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  hospital_name  VARCHAR(150) NOT NULL,
  user_id        INT UNSIGNED NULL,
  confirmed_by   VARCHAR(150) NOT NULL,
  units_total    INT UNSIGNED NOT NULL,
  changes        VARCHAR(255) NOT NULL,
  is_demo        TINYINT(1)   NOT NULL DEFAULT 0,
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  INDEX idx_checkins_hospital (hospital_name, created_at)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- donation_camps : voluntary blood donation camps organised by a hospital /
-- blood centre (or the admin). Donors can register that they will attend.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS donation_camps (
  id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
  title          VARCHAR(150) NOT NULL,
  organiser      VARCHAR(150) NOT NULL,
  venue          VARCHAR(200) NOT NULL,
  town           VARCHAR(60)  NOT NULL,
  camp_date      DATE         NOT NULL,
  start_time     TIME         NOT NULL,
  end_time       TIME         NOT NULL,
  contact        VARCHAR(40)  NULL,
  created_by     INT UNSIGNED NULL,
  is_demo        TINYINT(1)   NOT NULL DEFAULT 0,
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  INDEX idx_camps_date (camp_date),
  INDEX idx_camps_organiser (organiser, camp_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS camp_registrations (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  camp_id     INT UNSIGNED NOT NULL,
  donor_id    INT UNSIGNED NOT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT uq_camp_donor UNIQUE (camp_id, donor_id),
  CONSTRAINT fk_reg_camp FOREIGN KEY (camp_id) REFERENCES donation_camps (id) ON DELETE CASCADE,
  CONSTRAINT fk_reg_donor FOREIGN KEY (donor_id) REFERENCES donors (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- =====================================================================
-- Reporting views - open these in MySQL Workbench, e.g.
--   SELECT * FROM v_blood_stock;   SELECT * FROM v_donor_units;
-- =====================================================================

-- Units each donor has given (recorded = not rejected; verified = confirmed)
CREATE OR REPLACE VIEW v_donor_units AS
SELECT d.id AS donor_id,
       CONCAT('D-', LPAD(d.id, 4, '0'))                               AS donor_code,
       d.full_name, d.blood_group, d.city, u.email,
       COUNT(dn.id)                                                     AS donations_logged,
       COALESCE(SUM(CASE WHEN dn.status <> 'Rejected' THEN dn.units END), 0) AS units_recorded,
       COALESCE(SUM(CASE WHEN dn.status = 'Verified' THEN dn.units END), 0)  AS units_verified,
       MAX(CASE WHEN dn.status <> 'Rejected' THEN dn.donation_date END)  AS last_donation
FROM donors d
JOIN users u ON u.id = d.user_id
LEFT JOIN donations dn ON dn.donor_id = d.id
GROUP BY d.id, d.full_name, d.blood_group, d.city, u.email;

-- Units left, per blood group and hospital
CREATE OR REPLACE VIEW v_blood_stock AS
SELECT blood_group, component, hospital_name,
       SUM(status = 'Available' AND expires_on >= CURDATE())                      AS units_available,
       SUM(status = 'Available' AND expires_on BETWEEN CURDATE() AND CURDATE() + INTERVAL 7 DAY) AS expiring_in_7_days,
       SUM(status = 'Issued')                                                      AS units_issued,
       SUM(status = 'Available' AND expires_on < CURDATE())                       AS units_expired,
       SUM(status = 'Discarded')                                                   AS units_discarded
FROM blood_units
GROUP BY blood_group, component, hospital_name;

-- Units left, per blood group (all hospitals)
CREATE OR REPLACE VIEW v_blood_stock_by_group AS
SELECT blood_group,
       SUM(status = 'Available' AND expires_on >= CURDATE()) AS units_available,
       SUM(status = 'Issued')                                 AS units_issued
FROM blood_units
GROUP BY blood_group;

-- Every login / logout / failed login with the person's name
CREATE OR REPLACE VIEW v_login_history AS
SELECT lh.id, lh.created_at, lh.event, lh.role, lh.email,
       COALESCE(d.full_name, f.full_name, a.full_name, s.staff_name) AS full_name,
       s.hospital_name,
       lh.ip_address, lh.user_agent
FROM login_history lh
LEFT JOIN donors  d ON d.user_id = lh.user_id
LEFT JOIN finders f ON f.user_id = lh.user_id
LEFT JOIN admin   a ON a.user_id = lh.user_id
LEFT JOIN hospital_staff s ON s.user_id = lh.user_id;

-- Each emergency request: units needed, received (verified donations + units
-- issued from stock), still needed, and donations still awaiting verification
CREATE OR REPLACE VIEW v_request_units AS
SELECT r.id AS request_id, r.patient_name, r.blood_group, r.component, r.hospital_name, r.city, r.urgency,
       r.required_date, r.status, r.units_needed,
       COALESCE(dv.units, 0)                                        AS units_from_donations,
       COALESCE(ui.units, 0)                                        AS units_from_stock,
       COALESCE(dv.units, 0) + COALESCE(ui.units, 0)                AS units_received,
       GREATEST(r.units_needed - COALESCE(dv.units, 0) - COALESCE(ui.units, 0), 0) AS units_still_needed,
       COALESCE(dp.units, 0)                                        AS units_pending_verification
FROM blood_requests r
LEFT JOIN (SELECT request_id, SUM(units) AS units FROM donations WHERE status = 'Verified' GROUP BY request_id) dv
       ON dv.request_id = r.id
LEFT JOIN (SELECT request_id, SUM(units) AS units FROM donations WHERE status = 'Pending' GROUP BY request_id) dp
       ON dp.request_id = r.id
LEFT JOIN (SELECT issued_request_id, COUNT(*) AS units FROM blood_units
           WHERE status = 'Issued' AND issued_request_id IS NOT NULL GROUP BY issued_request_id) ui
       ON ui.issued_request_id = r.id;

-- When each hospital last confirmed its stock
CREATE OR REPLACE VIEW v_hospital_last_checkin AS
SELECT c.hospital_name, c.created_at AS last_confirmed, c.confirmed_by, c.units_total
FROM stock_checkins c
JOIN (SELECT hospital_name, MAX(id) AS max_id FROM stock_checkins GROUP BY hospital_name) m
  ON m.max_id = c.id;
