PRAGMA foreign_keys=ON;
CREATE TABLE topics(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE attempts(id INTEGER PRIMARY KEY, topic_id REFERENCES topics(id), question TEXT, correct INTEGER CHECK(correct IN (0,1)));
INSERT INTO topics VALUES(1,'Matrix Operations'),(2,'Conditional Probability'),(3,'Differentiation');
INSERT INTO attempts VALUES
(1,1,'Matrix dimensions',0),(2,1,'Row-column dot products',0),(3,1,'Identity matrix',0),(4,1,'Multiplication order',0),(5,1,'Matrix product',0),(6,1,'Matrix addition',1),
(7,2,'Conditional events',0),(8,2,'Law of total probability',0),(9,2,'Bayes theorem',0),(10,2,'Independent events',1),(11,2,'Sample spaces',1),
(12,3,'Chain rule',0),(13,3,'Power rule',1),(14,3,'Sum rule',1),(15,3,'Derivative of a constant',1);
INSERT INTO topics VALUES(4,'Integration');
INSERT INTO topics VALUES(5,'Linear Systems');
INSERT INTO topics VALUES(6,'Eigenvalues');
INSERT INTO topics VALUES(7,'Vector Projection');
INSERT INTO topics VALUES(8,'Discrete Distributions');
INSERT INTO topics VALUES(9,'Continuous Distributions');
INSERT INTO topics VALUES(10,'Descriptive Statistics');
INSERT INTO topics VALUES(11,'Numerical Root Finding');
INSERT INTO topics VALUES(12,'Gradient');

-- Deterministic simulated drill history. The original 15 records anchor regression checks.
WITH RECURSIVE drill(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM drill WHERE n<30)
INSERT INTO attempts(id, topic_id, question, correct)
SELECT 15+(topics.id-1)*30+n, topics.id, name || ' - practice drill ' || n,
       CASE WHEN topics.id BETWEEN 4 AND 11 AND n IN (5, 19) THEN 0 ELSE 1 END
FROM topics CROSS JOIN drill;
CREATE INDEX attempts_wrong_by_topic ON attempts(topic_id,id DESC) WHERE correct=0;
