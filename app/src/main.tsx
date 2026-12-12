import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { ChevronRight, LogOut, Plus, Search, Star, X } from "lucide-react";
import { api, ApiError, message, photo, type Booking, type CampusEvent, type User } from "./events";
import { EventCard, initialFilters, Spotlight, Toolbar } from "./Discovery";
import { EventEditor, SignIn } from "./Forms";
import { Reservation } from "./Reservation";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "./style.css";

function Modal({ children, close }: { children: ReactNode; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={dialog} aria-labelledby="dialog-title" onCancel={close}
    onClick={e => { if (e.target === e.currentTarget) close(); }}>
    <div className="dialog-body">
      <button className="close" onClick={close} aria-label="닫기"><X size={20} /></button>
      {children}
    </div>
  </dialog>;
}

type Panel = "account" | "detail" | "editor" | null;

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [mine, setMine] = useState(false);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [events, setEvents] = useState<CampusEvent[]>([]);
  const [featured, setFeatured] = useState<CampusEvent[]>([]);
  const [panel, setPanel] = useState<Panel>(null);
  const [selected, setSelected] = useState<CampusEvent>();
  const [filters, setFilters] = useState(initialFilters);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    api<User | null>("me").then(account => { if (active) setUser(account); })
      .catch(err => { if (active) setError(message(err)); });
    const timer = window.setInterval(() => setNow(Date.now()), 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    if (!user) {
      setBookings([]);
      return;
    }
    let active = true;
    api<Booking[]>("me/reservations").then(rows => { if (active) setBookings(rows); })
      .catch(err => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) setUser(null);
        setError(message(err));
      });
    return () => { active = false; };
  }, [user, mine]);

  useEffect(() => {
    if (search.trim() === query) return;
    const handle = window.setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 200);
    return () => window.clearTimeout(handle);
  }, [search, query]);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ ...filters, q: query, page: String(page) });
    setBusy(true);
    setError("");
    api<CampusEvent[]>("events?" + params)
      .then(rows => {
        if (!active) return;
        if (!query && !filters.unit && !filters.date && filters.sort === "date" && page === 1) {
          setFeatured(rows);
        }
        setEvents(previous => page === 1 ? rows : [...previous, ...rows]);
        setMore(rows.length === 30);
      })
      .catch(err => { if (active) setError(message(err)); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [filters, page, query, refresh]);

  function close() {
    setPanel(null);
    setSelected(undefined);
    if (!user) setMine(false);
  }

  function open(event: CampusEvent) {
    setSelected(event);
    setPanel("detail");
  }

  function browse() {
    setSelected(undefined);
    setPanel(null);
    setMine(false);
    setFilters(initialFilters);
    setPage(1);
    setQuery("");
    setSearch("");
    setError("");
  }

  function showBookings() {
    setMine(true);
    setPanel(user ? null : "account");
    setSelected(undefined);
    setError("");
  }

  async function logout() {
    try {
      await api("logout", {});
      setUser(null);
      browse();
    } catch (err) {
      setError(message(err));
    }
  }

  async function openBooking(id: number) {
    try {
      open(await api<CampusEvent>("events/" + id));
    } catch (err) {
      setError(message(err));
    }
  }

  const viewingBookings = mine && user;

  return <>
    <header>
      <div className="wrap header-content">
        <button className="brand" onClick={browse} aria-label="단국티켓 홈">
          <span className="ticket"><Star fill="white" size={16} /></span>단국티켓
        </button>
        <nav aria-label="주요 메뉴">
          <button onClick={browse} aria-current={!viewingBookings ? "page" : undefined}>행사 둘러보기</button>
          <button onClick={showBookings} aria-current={viewingBookings ? "page" : undefined}>내 예약</button>
        </nav>
        <label className="search">
          <Search size={19} />
          <input type="search" placeholder="행사 검색" aria-label="행사 검색" maxLength={100}
            value={search} onChange={e => { setMine(false); setSearch(e.target.value); }} />
        </label>
        {user ? <div className="account">
          <span>{user.username}님</span>
          <button aria-label="로그아웃" title="로그아웃" onClick={logout}><LogOut size={18} /></button>
        </div> : <button className="primary login" onClick={() => setPanel("account")}>로그인</button>}
      </div>
    </header>
    <main className="wrap">
      {error && <div role="alert" className="error">{error}
        <button onClick={() => { browse(); setRefresh(refresh + 1); }}>다시 조회</button>
      </div>}
      {viewingBookings ? <section className="bookings">
        <h1>내 예약</h1>
        {bookings.map(booking => <button key={booking.id} className="booking" onClick={() => openBooking(booking.id)}>
          <img alt="" src={photo(booking)} />
          <strong>{booking.title}</strong>
          <span>예약 완료</span>
          <ChevronRight size={18} />
        </button>)}
        {!bookings.length && <div className="empty">아직 예약한 행사가 없습니다.
          <button className="link" onClick={browse}>행사 둘러보기</button>
        </div>}
      </section> : <>
        {!query && <Spotlight events={featured} now={now} open={open} />}
        {user?.organizer && <button className="primary create" onClick={() => setPanel("editor")}>
          <Plus size={18} />행사 등록
        </button>}
        <Toolbar filters={filters} change={next => { setPage(1); setFilters(next); }} />
        <section className="grid" aria-label="행사 목록" aria-busy={busy}>
          {events.map(event => <EventCard key={event.id} event={event} open={open} now={now}
            booked={bookings.some(booking => booking.id === event.id)} />)}
        </section>
        {!busy && more && <button className="load" onClick={() => setPage(page + 1)}>행사 더 보기</button>}
        {busy && !events.length && <div role="status" className="empty">행사를 불러오는 중입니다.</div>}
        {!busy && !error && !events.length && <div className="empty">
          조건에 맞는 행사가 없습니다.<button className="link" onClick={browse}>전체 행사 보기</button>
        </div>}
      </>}
    </main>
    {panel && <Modal key={panel} close={close}>
      {panel === "account" && <SignIn complete={account => {
        setUser(account);
        setPanel(selected ? "detail" : null);
      }} />}
      {panel === "detail" && selected && <Reservation event={selected} user={user} now={now}
        booked={bookings.some(item => item.id === selected.id)}
        signIn={() => { setUser(null); setPanel("account"); }}
        onBook={() => setBookings(rows => [...rows.filter(row => row.id !== selected.id), selected])}
        showBookings={showBookings} edit={() => setPanel("editor")} />}
      {panel === "editor" && <EventEditor event={selected} saved={() => {
        browse();
        setRefresh(refresh + 1);
      }} />}
    </Modal>}
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
