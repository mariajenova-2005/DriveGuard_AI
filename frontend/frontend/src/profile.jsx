import React from 'react'

export const errMsg = (e) => e?.response?.data?.detail || e.message

export const SECTIONS = [
  ['👤 Personal details', [
    ['full_name', 'Full name *', 'text', 'Maria Kumar', "2–60 letters (spaces . ' - allowed)"],
    ['phone', 'Phone *', 'tel', '+919876543210', 'Country code + number. 10-digit Indian numbers are read as +91'],
    ['dob', 'Date of birth', 'date', '', 'YYYY-MM-DD · must be 18 or older'],
    ['blood_group', 'Blood group', ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'], '', 'Shown to your emergency contact'],
    ['address', 'Address', 'text', '12, Anna Salai, Chennai', 'Max 300 characters']]],
  ['🪪 Driving licence', [
    ['license_number', 'Licence number', 'text', 'TN0720110012345', 'State (2 letters) + RTO (2 digits) + year (4) + 7 digits'],
    ['license_expiry', 'Licence expiry', 'date', '', 'YYYY-MM-DD']]],
  ['🚗 Vehicle', [
    ['vehicle_number', 'Vehicle number', 'text', 'TN01AB1234', 'State + 2 digits + 1–3 letters + 4 digits (or 22BH1234AB)'],
    ['vehicle_model', 'Make & model', 'text', 'Hyundai i20', 'Max 80 characters'],
    ['vehicle_type', 'Vehicle type', ['Car', 'Bike', 'Van', 'Truck', 'Bus', 'Other'], '', '']]],
  ['🚨 Emergency contact (alerted after an accident)', [
    ['ec_name', 'Contact name *', 'text', 'Lakshmi Kumar', '2–60 letters'],
    ['ec_relation', 'Relationship', 'text', 'Mother', 'Letters only'],
    ['ec_phone', 'Contact phone *', 'tel', '+919123456789', 'Must differ from your own number. SMS/WhatsApp alerts go here'],
    ['ec_email', 'Contact email', 'email', 'name@example.com', 'Alert e-mail goes here (recommended)']]],
]
export const KINDS = [['rc_book', '📘 RC Book'], ['driving_license', '🪪 Driving licence'], ['vehicle_photo', '🚗 Vehicle photo'], ['insurance', '🛡️ Insurance']]

// Resize photos to <=1600 px JPEG so uploads stay small; PDFs pass through.
export function fileToDataUrl(file) {
  return new Promise((res, rej) => {
    const r = new FileReader()
    r.onerror = () => rej(new Error('Could not read file'))
    r.onload = () => {
      if (!file.type.startsWith('image/')) return res(r.result)
      const img = new Image()
      img.onload = () => {
        const k = Math.min(1, 1600 / Math.max(img.width, img.height)), c = document.createElement('canvas')
        c.width = img.width * k; c.height = img.height * k
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); res(c.toDataURL('image/jpeg', 0.85))
      }
      img.onerror = () => rej(new Error('Not a valid image'))
      img.src = r.result
    }
    r.readAsDataURL(file)
  })
}

export function Fields({ values, onChange }) {
  return SECTIONS.map(([title, fields]) => (
    <fieldset key={title}><legend>{title}</legend>
      <div className="f-grid">
        {fields.map(([k, label, type, ph, hint]) => (
          <label key={k}><span>{label}</span>
            {Array.isArray(type)
              ? <select value={values[k] || ''} onChange={(e) => onChange(k, e.target.value)}><option value="">Select…</option>{type.map((o) => <option key={o}>{o}</option>)}</select>
              : <input type={type || 'text'} placeholder={ph} value={values[k] || ''} onChange={(e) => onChange(k, e.target.value)} />}
            {hint && <em>{hint}</em>}
          </label>
        ))}
      </div>
    </fieldset>
  ))
}
