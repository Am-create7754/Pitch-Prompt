import { useEffect, useRef, useState } from 'react'
import './entity-search.css'

let idCounter = 0

/**
 * Autocomplete backed by the real `/api/players/search` (or teams/matches) endpoint
 * (Phase 11 requirement 15) -- debounced, keyboard-navigable, never a hardcoded
 * frontend player list.
 *
 * @param {{value: string, onChange: (text: string) => void, onSelect: (hit: {id:string, display_name:string}) => void, search: (q: string, signal: AbortSignal) => Promise<Array>, placeholder?: string, label: string}} props
 */
export default function EntitySearchInput({ value, onChange, onSelect, search, placeholder, label }) {
  const [options, setOptions] = useState([])
  const [open, setOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(-1)
  const containerRef = useRef(null)
  const idRef = useRef(`entity-search-${idCounter++}`)

  useEffect(() => {
    if (!value || value.trim().length < 2) {
      setOptions([])
      return undefined
    }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      search(value, controller.signal)
        .then((results) => {
          setOptions(results || [])
          setOpen(true)
        })
        .catch(() => {})
    }, 200)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [value, search])

  useEffect(() => {
    function handleClickOutside(e) {
      if (containerRef.current && !containerRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  function selectOption(hit) {
    onSelect(hit)
    setOpen(false)
    setActiveIndex(-1)
  }

  function handleKeyDown(e) {
    if (!open || options.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((i) => Math.min(i + 1, options.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && activeIndex >= 0) {
      e.preventDefault()
      selectOption(options[activeIndex])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  return (
    <div className="entity-search" ref={containerRef}>
      <label htmlFor={idRef.current} className="entity-search-label">
        {label}
      </label>
      <input
        id={idRef.current}
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-controls={`${idRef.current}-listbox`}
        aria-autocomplete="list"
        autoComplete="off"
        value={value}
        placeholder={placeholder}
        onChange={(e) => {
          onChange(e.target.value)
          setActiveIndex(-1)
        }}
        onFocus={() => options.length > 0 && setOpen(true)}
        onKeyDown={handleKeyDown}
      />
      {open && options.length > 0 && (
        <ul className="entity-search-list" id={`${idRef.current}-listbox`} role="listbox">
          {options.map((opt, i) => (
            <li
              key={opt.id}
              role="option"
              aria-selected={i === activeIndex}
              className={i === activeIndex ? 'active' : ''}
              onMouseDown={() => selectOption(opt)}
            >
              {opt.display_name}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
