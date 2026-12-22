import React, { useEffect, useState } from 'react'
import axios from 'axios'
import App from './App.jsx'
import ProfilePage from './components/ProfilePage'

const EMPTY = { full_name: '', ec_name: '', ec_phone: '', ec_email: '', vehicle_number: '' }

export default function Root() {
  const [user, setUser] = useState(EMPTY), [tab, setTab] = useState('dash'), [err, setErr] = useState('')
  useEffect(() => { axios.get('/api/account/me').then((r) => setUser(r.data)).catch((e) => setErr(`Profile service unreachable (${e.response?.status || e.message}). Restart the server so the new backend loads.`)) }, [])
  const incomplete = !user.ec_phone && !user.ec_email
  return (
    <>
      <nav className="topnav">
        <button className={tab === 'dash' ? 'on' : ''} onClick={() => setTab('dash')}>📊 Dashboard</button>
        <button className={tab === 'profile' ? 'on' : ''} onClick={() => setTab('profile')}>👤 Profile & documents</button>
        <span className="who">{user.full_name ? `🚗 ${user.full_name}${user.vehicle_number ? ' · ' + user.vehicle_number : ''}` : ''}</span>
      </nav>
      {err && <div className="setup-banner bad">⚠ {err}</div>}
      {!err && incomplete && tab === 'dash' && (
        <div className="setup-banner">⚠ Add your details and an emergency contact so accident alerts can reach someone.
          <button onClick={() => setTab('profile')}>Open Profile</button></div>
      )}
      <div hidden={tab !== 'dash'}><App user={user} /></div>
      {tab === 'profile' && <ProfilePage user={user} onUser={setUser} />}
    </>
  )
}
