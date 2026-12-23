'use client';

import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check } from 'lucide-react';

type Props = React.SelectHTMLAttributes<HTMLSelectElement>;
type Item = { index: number; label: string; disabled: boolean; group: string };
type Position = { left: number; width: number; top?: number; bottom?: number; maxHeight: number };

function itemsFrom(select: HTMLSelectElement): Item[] {
  return Array.from(select.options).flatMap((option, index) => {
    const group = option.parentElement instanceof HTMLOptGroupElement ? option.parentElement : null;
    return option.hidden || group?.hidden ? [] : [{
      index, label: option.label || option.text, disabled: option.disabled || !!group?.disabled,
      group: group?.label ?? '',
    }];
  });
}

/**
 * Retains the real HTML select as the closed control and form field (value,
 * validation, disabled state, labels and native change events). Only the popup
 * is replaced; no value mapping or page-specific business logic is duplicated.
 */
export default function ZafebSelect({ children, className, onChange, onPointerDown, onMouseDown, onClick, onKeyDown, onBlur,
  multiple, size, disabled, ...props }: Props) {
  const select = useRef<HTMLSelectElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState(-1);
  const [active, setActive] = useState(-1);
  const [query, setQuery] = useState('');
  const [position, setPosition] = useState<Position | null>(null);
  // Preserve native behavior for future multi-select/listbox fields, which
  // have different selection semantics from single-choice dropdowns.
  const nativeList = multiple || (size != null && size > 1);
  const visible = items.filter(x => !query.trim() || x.label.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const enabled = visible.filter(x => !x.disabled);

  function measure() {
    const el = select.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.bottom < 0 || rect.top > window.innerHeight) { setOpen(false); return; }
    const below = window.innerHeight - rect.bottom - 8;
    const above = rect.top - 8;
    const up = below < 180 && above > below;
    const width = Math.min(Math.max(rect.width, 160), Math.max(1, window.innerWidth - 16));
    setPosition({
      left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)), width,
      ...(up ? { bottom: window.innerHeight - rect.top + 4 } : { top: rect.bottom + 4 }),
      maxHeight: Math.max(0, Math.min(340, up ? above : below)),
    });
  }

  function show() {
    const el = select.current;
    if (!el || el.disabled || nativeList) return;
    const next = itemsFrom(el);
    const current = el.selectedIndex;
    setItems(next);
    setSelected(current);
    setActive(next.some(o => o.index === current && !o.disabled) ? current : (next.find(o => !o.disabled)?.index ?? -1));
    setQuery('');
    measure();
    setOpen(true);
  }

  function close(restore = false) {
    setOpen(false);
    if (restore) select.current?.focus({ preventScroll: true });
  }

  function choose(index: number) {
    const el = select.current;
    if (!el || el.disabled) return;
    const target = itemsFrom(el).find(o => o.index === index && !o.disabled);
    if (!target) return;
    if (el.selectedIndex !== index) {
      el.selectedIndex = index;
      // React's select onChange listens to native bubbling change; consumers
      // still receive the original HTMLSelectElement as e.target/currentTarget.
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }
    close(true);
  }

  function navigate(key: string) {
    if (!enabled.length) return;
    const at = enabled.findIndex(x => x.index === active);
    const next = key === 'Home' ? 0 : key === 'End' ? enabled.length - 1 :
      key === 'ArrowUp' || key === 'PageUp' ? Math.max(0, at < 0 ? enabled.length - 1 : at - (key === 'PageUp' ? 8 : 1)) :
        Math.min(enabled.length - 1, at + (key === 'PageDown' ? 8 : 1));
    setActive(enabled[next].index);
  }

  function keyboard(e: React.KeyboardEvent<HTMLElement>, inSearch = false) {
    if (e.defaultPrevented || nativeList || disabled) return;
    const nav = ['ArrowDown', 'ArrowUp', 'Home', 'End', 'PageDown', 'PageUp'];
    if (e.key === 'Escape' && open) {
      e.preventDefault(); e.stopPropagation(); close(true);
    } else if (e.key === 'Tab' && open) {
      close(inSearch);
    } else if (nav.includes(e.key) && !(inSearch && (e.key === 'Home' || e.key === 'End'))) {
      e.preventDefault(); e.stopPropagation();
      if (open) navigate(e.key); else show();
    } else if (e.key === 'Enter' || (e.key === ' ' && !inSearch)) {
      e.preventDefault(); e.stopPropagation();
      if (open) { if (enabled.some(x => x.index === active)) choose(active); }
      else show();
    } else if (!inSearch && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      if (!open) {
        show();
        const options = select.current ? itemsFrom(select.current) : [];
        if (options.length > 10) setQuery(e.key);
        else {
          const hit = options.find(x => !x.disabled && x.label.toLocaleLowerCase().startsWith(e.key.toLocaleLowerCase()));
          if (hit) setActive(hit.index);
        }
      } else if (items.length > 10) {
        setQuery(q => q + e.key);
      } else {
        const hit = enabled.find(x => x.label.toLocaleLowerCase().startsWith(e.key.toLocaleLowerCase()));
        if (hit) setActive(hit.index);
      }
    }
  }

  useLayoutEffect(() => {
    if (!open) return;
    measure();
    if (items.length > 10) search.current?.focus({ preventScroll: true });
  // Focus search only when opening, not when options/query change.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const el = select.current;
    if (!el) return;
    const update = () => {
      const next = itemsFrom(el);
      setItems(next);
      setSelected(el.selectedIndex);
      if (el.disabled) setOpen(false);
    };
    const observer = new MutationObserver(update);
    observer.observe(el, { childList: true, subtree: true, attributes: true, characterData: true });
    const outside = (e: PointerEvent) => {
      if (!el.contains(e.target as Node) && !popup.current?.contains(e.target as Node)) setOpen(false);
    };
    const layout = (e: Event) => {
      if (e.target instanceof Node && popup.current?.contains(e.target)) return;
      measure();
    };
    document.addEventListener('pointerdown', outside, true);
    window.addEventListener('resize', layout);
    window.addEventListener('scroll', layout, true);
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    ro?.observe(el);
    return () => {
      observer.disconnect(); ro?.disconnect();
      document.removeEventListener('pointerdown', outside, true);
      window.removeEventListener('resize', layout);
      window.removeEventListener('scroll', layout, true);
    };
  }, [open]);

  // If a controlled value changes from outside while the menu is open.
  useEffect(() => {
    if (open && select.current) setSelected(select.current.selectedIndex);
  }, [props.value, open]);
  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);
  useEffect(() => {
    if (!open) return;
    if (!enabled.some(x => x.index === active)) setActive(enabled[0]?.index ?? -1);
  }, [open, query, items, active]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (open && active >= 0) {
      const node = popup.current?.querySelector<HTMLElement>(`[data-option-index="${active}"]`);
      if (node && node.parentElement) {
        const list = node.closest<HTMLElement>('[role="listbox"]');
        if (list) {
          const a = node.getBoundingClientRect(), b = list.getBoundingClientRect();
          if (a.top < b.top) list.scrollTop -= b.top - a.top;
          else if (a.bottom > b.bottom) list.scrollTop += a.bottom - b.bottom;
        }
      }
    }
  }, [active, open]);

  return <>
    <select
      {...props}
      ref={select}
      className={className}
      multiple={multiple}
      size={size}
      disabled={disabled}
      data-zafeb-select={nativeList ? undefined : ''}
      aria-expanded={nativeList ? undefined : open}
      aria-controls={open ? id : undefined}
      aria-activedescendant={open && active >= 0 ? `${id}-${active}` : undefined}
      onChange={onChange}
      onPointerDown={e => {
        onPointerDown?.(e);
        if (e.defaultPrevented || nativeList || disabled || e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.focus({ preventScroll: true });
        if (open) close(); else show();
      }}
      onMouseDown={e => { onMouseDown?.(e); if (!nativeList && !disabled) e.preventDefault(); }}
      onClick={e => {
        onClick?.(e);
        if (nativeList || disabled || e.defaultPrevented) return;
        e.preventDefault();
        e.stopPropagation();
        // Keyboard or assistive-technology activation has no pointer event.
        if (e.detail === 0 && !open) show();
      }}
      onKeyDown={e => { onKeyDown?.(e); keyboard(e); }}
      onBlur={e => {
        onBlur?.(e);
        if (!popup.current?.contains(e.relatedTarget as Node | null)) close();
      }}
    >{children}</select>
    {open && position && typeof document !== 'undefined' && createPortal(
      <div ref={popup} data-zafeb-dropdown-panel="" className="zafeb-native-popup"
        style={{ left: position.left, width: position.width, top: position.top, bottom: position.bottom, maxHeight: position.maxHeight }}
        onClick={e => e.stopPropagation()}
        onBlur={e => {
          if (!popup.current?.contains(e.relatedTarget as Node | null) && e.relatedTarget !== select.current) close();
        }}>
        {items.length > 10 && (
          <div className="zafeb-dropdown-search">
            <input ref={search} aria-label="Search options" value={query} onChange={e => setQuery(e.target.value)}
              onKeyDown={e => keyboard(e, true)} placeholder="Search..." autoComplete="off" />
          </div>
        )}
        <div id={id} role="listbox" aria-label={props['aria-label'] || props.title || 'Options'} className="zafeb-native-options">
          {!visible.length && <div className="zafeb-dropdown-empty">No results</div>}
          {visible.map((item, i) => <React.Fragment key={item.index}>
            {item.group && (i === 0 || visible[i-1].group !== item.group) && <div className="zafeb-dropdown-group">{item.group}</div>}
            <div id={`${id}-${item.index}`} role="option" aria-selected={item.index === selected} aria-disabled={item.disabled}
              data-option-index={item.index} data-active={item.index === active ? 'true' : undefined}
              className="zafeb-native-option" onPointerMove={() => { if (!item.disabled && active !== item.index) setActive(item.index); }}
              onMouseDown={e => e.preventDefault()} onClick={() => { if (!item.disabled) choose(item.index); }}>
              <span>{item.label}</span>{item.index === selected && <Check size={14} aria-hidden="true" />}
            </div>
          </React.Fragment>)}
        </div>
      </div>, document.body
    )}
  </>;
}
