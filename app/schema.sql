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
    venue text NOT NULL DEFAULT '',
    audience text NOT NULL DEFAULT '',
    event_date date NOT NULL,
    opens_at timestamptz NOT NULL,
    closes_at timestamptz NOT NULL,
    capacity integer NOT NULL CHECK (capacity > 0),
    reserved integer NOT NULL DEFAULT 0 CHECK (reserved BETWEEN 0 AND capacity),
    CHECK (opens_at < closes_at)
);
-- Only new course labs receive example events.
INSERT INTO events(owner_id,title,unit,venue,event_date,opens_at,closes_at,capacity)
SELECT m.id, sample.title, sample.unit, sample.venue, current_date + sample.days,
       now() + sample.start_offset, now() + sample.end_offset, sample.capacity
FROM members m CROSS JOIN (VALUES
    ('캠퍼스 영화 상영회', '학교', '학생회관 혜당홀', 7, interval '-1 day', interval '6 days', 30),
    ('생성형 AI 실전 워크숍', '학과', '소프트웨어ICT관 201호', 8, '-2 days', '36 hours', 40),
    ('도자기 원데이 클래스', '단과대', '미술관 도예실', 9, '-3 days', '7 days', 20),
    ('단국 캠퍼스 릴레이', '학교', '죽전캠퍼스 대운동장', 10, '2 days', '8 days', 100),
    ('시각디자인 졸업 전시회', '학과', '미술관 갤러리', 11, '-1 day', '10 days', 80),
    ('어쿠스틱 라이브 콘서트', '단과대', '음악관 콘서트홀', 12, '-1 day', '11 days', 120),
    ('현직 선배와의 취업 토크', '단과대', '상경관 209호', 13, '3 days', '12 days', 60),
    (to_char(current_date+14, 'YYYY') || ' 단국 뮤직 페스티벌', '학교', '죽전캠퍼스 대운동장', 14, '-1 day', '13 days', 500)
) AS sample(title,unit,venue,days,start_offset,end_offset,capacity)
WHERE m.organizer;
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
