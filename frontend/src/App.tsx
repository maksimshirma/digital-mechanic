import { useTranslation } from 'react-i18next'
import './App.css'
import { useHealth } from './useHealth.ts'

function App() {
  const { t } = useTranslation()
  const { status, retry } = useHealth()

  return (
    <main className="shell">
      <h1 className="shell__title">{t('shell.title')}</h1>
      <p className={`shell__health shell__health--${status}`} role="status">
        {t('shell.health.label')}: {t(`shell.health.${status}`)}
      </p>
      {status === 'unavailable' && (
        <button type="button" className="shell__retry" onClick={retry}>
          {t('shell.health.retry')}
        </button>
      )}
    </main>
  )
}

export default App
