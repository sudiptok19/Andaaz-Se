import { Link, NavLink, Outlet, ScrollRestoration } from 'react-router'
import { api } from '../services/api'

function Wordmark() {
  return (
    <Link
      to="/"
      className="inline-flex items-center border-2 border-ink bg-highlight px-2 py-1 shadow-brutal-sm"
      aria-label="Andaaz Se — home"
    >
      <span className="whitespace-nowrap font-display text-title font-bold tracking-tight max-[359px]:text-[15px]">ANDAAZ SE</span>
    </Link>
  )
}

const navLink = ({ isActive }: { isActive: boolean }) =>
  `inline-flex min-h-10 items-center whitespace-nowrap px-1 font-mono text-label uppercase ${isActive ? 'underline decoration-2 underline-offset-4' : 'hover:underline hover:decoration-2 hover:underline-offset-4'}`

export function Layout() {
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-surface-bright focus:p-2">
        Skip to content
      </a>

      {api.mode === 'mock' && (
        <div className="border-b-2 border-ink bg-ink px-4 py-1 text-center font-mono text-label-sm uppercase text-surface print:hidden">
          Preview mode · sample data · not connected to AWS yet
        </div>
      )}

      <header className="sticky top-0 z-30 border-b-2 border-ink bg-surface-container print:hidden">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-2 px-4 py-3 max-[359px]:px-3 md:px-8 md:py-4">
          <Wordmark />
          <nav aria-label="Primary" className="flex items-center gap-2 sm:gap-3 md:gap-8">
            <NavLink to="/library" className={navLink}>
              My recipes
            </NavLink>
            <Link
              to="/new"
              className="brutal-press inline-flex min-h-10 items-center border-2 border-ink bg-primary px-3 font-mono max-[359px]:px-2 text-label font-medium uppercase"
            >
              Record
            </Link>
          </nav>
        </div>
      </header>

      <main id="main" className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-6 md:px-8 md:py-12">
        <Outlet />
      </main>

      <footer className="border-t-2 border-ink bg-ink text-surface print:hidden">
        <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-6 md:flex-row md:items-center md:justify-between md:px-8">
          <p className="font-display text-title font-bold text-highlight">
            “Every family has a secret ingredient. Let’s make sure it isn’t forgotten.”
          </p>
          <span className="font-mono text-label-sm uppercase">Andaaz Se · Grandma knows the recipe</span>
        </div>
      </footer>
      <ScrollRestoration />
    </div>
  )
}
