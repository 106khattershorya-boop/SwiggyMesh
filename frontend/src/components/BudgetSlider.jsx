export default function BudgetSlider({ value, onChange, min = 80, max = 300, step = 10 }) {
  return (
    <div>
      <input type="range" min={min} max={max} step={step} value={value}
        aria-label="Budget in rupees" onChange={(e) => onChange(Number(e.target.value))} />
      <div className="row between small muted"><span>₹{min}</span><span>₹{max}</span></div>
    </div>
  )
}
