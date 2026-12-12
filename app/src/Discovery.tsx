import { useState } from "react";
import { ArrowRight, CalendarDays, ChevronDown, ChevronLeft, ChevronRight, MapPin, Sparkles, X } from "lucide-react";
import { eventDay, instant, photo, registration, units, type CampusEvent } from "./events";

type EventProps = { event: CampusEvent; open: (event: CampusEvent) => void };

function Schedule({ event }: Pick<EventProps, "event">) {
  return <div className="schedule">
    <span><CalendarDays aria-hidden="true" />{eventDay(event.event_date)}</span>
    {event.venue && <span><MapPin aria-hidden="true" />{event.venue}</span>}
  </div>;
}

export function Spotlight({ events, now, open }: Omit<EventProps, "event"> & { events: CampusEvent[]; now: number }) {
  const [index, setIndex] = useState(0);
  const active = events.filter(event => instant(event.closes_at).getTime() >= now);
  const picks = active.filter(event => /페스티벌|콘서트|전시회/.test(event.title)).reverse();
  const slides = [...picks, ...active.filter(event => !picks.includes(event))].slice(0, 3);
  if (!slides.length) return null;
  const current = index % slides.length;
  const event = slides[current];

  return <section className="spotlight" aria-label="추천 행사">
    <img className="backdrop" src={photo(event)} alt="" fetchPriority="high" />
    <div className="feature-content" aria-live="polite">
      <span className="feature-label"><Sparkles size={16} />추천 행사</span>
      <h1>{event.title}</h1>
      <Schedule event={event} />
      <button className="more" onClick={() => open(event)}>자세히 보기<ArrowRight size={17} /></button>
    </div>
    {slides.length > 1 && <div className="slider">
      <button aria-label="이전 추천 행사" onClick={() => setIndex((current + slides.length - 1) % slides.length)}><ChevronLeft /></button>
      <span>{current + 1} <i>/</i> {slides.length}</span>
      <button aria-label="다음 추천 행사" onClick={() => setIndex((current + 1) % slides.length)}><ChevronRight /></button>
    </div>}
  </section>;
}

export type Filters = { unit: string; date: string; sort: string };
export const initialFilters = { unit: "", date: "", sort: "date" };

export function Toolbar({ filters, change }: { filters: Filters; change: (filters: Filters) => void }) {
  return <div className="toolbar">
    <h2>캠퍼스 행사</h2>
    <div className="units" role="group" aria-label="주최 단위">
      {["", ...units].map(unit =>
        <button key={unit} aria-pressed={filters.unit === unit}
          onClick={() => change({ ...filters, unit })}>{unit || "전체"}</button>
      )}
    </div>
    <div className="tools">
      <label className="date-picker">
        <CalendarDays size={17} />
        {filters.date ? filters.date.replaceAll("-", ".") : "날짜 선택"}
        <input aria-label="행사 날짜" type="date" value={filters.date}
          onClick={e => e.currentTarget.showPicker?.()}
          onChange={e => change({ ...filters, date: e.target.value })} />
      </label>
      {filters.date && <button className="clear" aria-label="날짜 초기화" onClick={() => change({ ...filters, date: "" })}><X size={16} /></button>}
      <label className="order">
        <select aria-label="정렬" value={filters.sort} onChange={e => change({ ...filters, sort: e.target.value })}>
          <option value="date">행사일순</option>
          <option value="closing">마감일순</option>
          <option value="new">최신등록순</option>
        </select>
        <ChevronDown size={16} />
      </label>
    </div>
  </div>;
}

export function EventCard({ event, open, now, booked }: EventProps & { now: number; booked: boolean }) {
  const status = booked ? "예약 완료" : registration(event, now);
  return <button className="event" onClick={() => open(event)}>
    <span className="cover">
      <img src={photo(event)} alt="" loading="lazy" />
      <span className="status" data-status={status}>{status}</span>
    </span>
    <span className="card-title"><strong>{event.title}</strong><span>{event.unit}</span></span>
    <Schedule event={event} />
  </button>;
}
