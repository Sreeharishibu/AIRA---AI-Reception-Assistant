-- Run once as the MySQL root user:   mysql -u root -p < setup_mysql.sql
-- (then use the same user/password in your .env file)
CREATE DATABASE IF NOT EXISTS aira_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'aira'@'localhost' IDENTIFIED BY 'change-me';
GRANT ALL PRIVILEGES ON aira_db.* TO 'aira'@'localhost';
-- the Django test runner creates a temporary "test_aira_db" database:
GRANT ALL PRIVILEGES ON `test\_aira\_db`.* TO 'aira'@'localhost';
FLUSH PRIVILEGES;
