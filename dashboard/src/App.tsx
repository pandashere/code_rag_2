import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Shell } from './components/layout/Shell'
import { ThemeToggle } from './components/layout/ThemeToggle'
import { Forks } from './pages/Forks'
import { Overview } from './pages/Overview'
import { Repositories } from './pages/Repositories'
import { RepoDetail } from './pages/RepoDetail'
import { Storage } from './pages/Storage'

export default function App() {
  return (
    <BrowserRouter basename="/dashboard">
      <Shell>
        <ThemeToggle />
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/repositories" element={<Repositories />} />
          <Route path="/repositories/:id" element={<RepoDetail />} />
          <Route path="/forks" element={<Forks />} />
          <Route path="/storage" element={<Storage />} />
        </Routes>
      </Shell>
    </BrowserRouter>
  )
}
