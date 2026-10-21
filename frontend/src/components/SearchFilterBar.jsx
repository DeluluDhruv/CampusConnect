import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { SelectField } from './Fields.jsx'
import { CATEGORIES, LOCATIONS, REPORT_TYPES, STATUSES } from '../data/options.js'

const toOptions = (obj) => Object.entries(obj).map(([value, label]) => ({ value, label }))
const SINCE_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
]

// Controlled toolbar: it shows `filters` and reports changes through onChange.
export default function SearchFilterBar({ filters, onChange, onClear, hasFilters }) {
  const set = (key) => (e) => onChange({ ...filters, [key]: e.target.value })
  return (
    <form className="toolbar" role="search" aria-label="Search and filter reports" onSubmit={(e) => e.preventDefault()}>
      <div className="field">
        <label className="field__label" htmlFor="search-q">Search reports</label>
        <div className="search-box">
          <Icon name="search" />
          <input
            id="search-q" className="input" type="search" placeholder="e.g. calculator, blue, library"
            value={filters.q} onChange={set('q')}
          />
        </div>
      </div>
      <div className="toolbar__row">
        <SelectField label="Type" placeholder="All types" options={toOptions(REPORT_TYPES)} value={filters.type} onChange={set('type')} />
        <SelectField label="Category" placeholder="All categories" options={CATEGORIES} value={filters.category} onChange={set('category')} />
        <SelectField label="Location" placeholder="All locations" options={LOCATIONS} value={filters.location} onChange={set('location')} />
        <SelectField label="Date" placeholder="Any time" options={SINCE_OPTIONS} value={filters.since} onChange={set('since')} />
        <SelectField label="Status" placeholder="Any status" options={toOptions(STATUSES)} value={filters.status} onChange={set('status')} />
      </div>
      <div className="toolbar__footer">
        <span />
        <Button size="small" onClick={onClear} disabled={!hasFilters}>Clear filters</Button>
      </div>
    </form>
  )
}
