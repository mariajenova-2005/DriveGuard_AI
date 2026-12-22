import React, { useEffect, useState } from 'react'

// Shown while Emergency Mode is active: one-tap call / WhatsApp / SMS to the driver's emergency contact.
export default function EmergencyBar({ user }) {
  const [loc, setLoc] = useState('')
  useEffect(() => { navigator.geolocation?.getCurrentPosition((p) => setLoc(`https://maps.google.com/?q=${p.coords.latitude},${p.coords.longitude}`), () => {}) }, [])
  const phone = (user.ec_phone || '').replace(/[^\d+]/g, '')
  const text = encodeURIComponent(`EMERGENCY! ${user.full_name || 'The driver'} needs help. Vehicle ${user.vehicle_number || 'n/a'} (${user.vehicle_model || ''}). Blood group ${user.blood_group || 'n/a'}. ${loc ? 'Location: ' + loc : ''} — sent by DriveGuard AI`)
  return (
    <div className="ebar">
      <b>🚨 Emergency contact:</b>
      {phone ? <>
        <span>{user.ec_name} {user.ec_relation && `(${user.ec_relation})`} · {user.ec_phone}</span>
        <a className="btn" href={`tel:${phone}`}>📞 Call now</a>
        <a className="btn" target="_blank" rel="noreferrer" href={`https://wa.me/${phone.replace('+', '')}?text=${text}`}>💬 WhatsApp</a>
        <a className="btn" href={`sms:${phone}?body=${text}`}>✉ SMS</a>
      </> : <span>No emergency contact saved. Add one in Profile.</span>}
    </div>
  )
}
