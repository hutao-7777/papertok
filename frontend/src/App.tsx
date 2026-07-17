import { Routes, Route } from 'react-router-dom'

function App() {
  return (
    <div className="min-h-screen bg-page text-text-primary font-body">
      <Routes>
        <Route path="/" element={<div className="p-8 font-display text-3xl">Home</div>} />
        <Route path="/search" element={<div className="p-8 font-display text-3xl">Search</div>} />
        <Route path="/paper/:arxivId" element={<div className="p-8 font-display text-3xl">Paper Detail</div>} />
        <Route path="/settings" element={<div className="p-8 font-display text-3xl">Settings</div>} />
        <Route path="/subscriptions" element={<div className="p-8 font-display text-3xl">Subscriptions</div>} />
      </Routes>
    </div>
  )
}

export default App
