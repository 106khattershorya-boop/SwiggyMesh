export const DIETS = [
  { id: 'veg', label: 'Veg' },
  { id: 'non_veg', label: 'Non-Veg' },
  { id: 'eggetarian', label: 'Eggetarian' },
  { id: 'jain', label: 'Jain' },
]
export const dietLabel = (id) => DIETS.find((d) => d.id === id)?.label || id

export function DietMark({ diet }) { return <span className={`diet-sq ${diet}`} aria-label={diet} /> }

export default function DietChips({ value, onChange }) {
  return (
    <div className="chips" role="radiogroup" aria-label="Diet">
      {DIETS.map((d) => (
        <button key={d.id} type="button" role="radio" aria-checked={value === d.id}
          className={`chip ${value === d.id ? 'on' : ''}`} onClick={() => onChange(d.id)}>
          <span className={`dot ${d.id}`} /> {d.label}
        </button>
      ))}
    </div>
  )
}
