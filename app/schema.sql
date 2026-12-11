CREATE TABLE members (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL UNIQUE,
    password_hash text,
    department text NOT NULL,
    organizer boolean NOT NULL DEFAULT false
);
INSERT INTO members(username, department, organizer) VALUES ('organizer', '학교', true);
CREATE TABLE sessions (
    digest text PRIMARY KEY,
    member_id bigint NOT NULL REFERENCES members,
    expires_at timestamptz NOT NULL DEFAULT now() + interval '8 hours'
);
CREATE TABLE events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES members,
    title text NOT NULL,
    unit text NOT NULL,
    audience text NOT NULL DEFAULT '',
    event_date date NOT NULL,
    opens_at timestamptz NOT NULL,
    closes_at timestamptz NOT NULL,
    capacity integer NOT NULL CHECK (capacity > 0),
    reserved integer NOT NULL DEFAULT 0 CHECK (reserved BETWEEN 0 AND capacity),
    CHECK (opens_at < closes_at)
);
INSERT INTO events(owner_id,title,unit,event_date,opens_at,closes_at,capacity)
SELECT id,'캠퍼스 영화 상영회','학교',current_date+7,now()-interval '1 day',now()+interval '6 days',30
FROM members WHERE organizer;
CREATE TABLE reservations (
    event_id bigint NOT NULL REFERENCES events,
    student_id bigint NOT NULL REFERENCES members,
    PRIMARY KEY(event_id, student_id)
);
GRANT SELECT ON members, sessions, events, reservations TO booking;
GRANT INSERT(username,password_hash,department) ON members TO booking;
GRANT INSERT, DELETE ON sessions TO booking;
GRANT INSERT, UPDATE ON events TO booking;
GRANT INSERT ON reservations TO booking;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO booking;
