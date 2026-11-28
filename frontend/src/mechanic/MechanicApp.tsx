import { Button, FormControlLabel, MenuItem, Stack, Switch, ThemeProvider } from '@mui/material'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AgentThread } from '../agent/AgentThread.tsx'
import { ChatInput } from '../agent/ChatInput.tsx'
import { useAgent } from '../agent/useAgent.ts'
import { OnboardingTour } from '../onboarding/OnboardingTour.tsx'
import { markTourSeen, tourSeen } from '../onboarding/tourFlag.ts'
import { AppShell } from '../shell/AppShell.tsx'
import { DraftStep } from '../ticket/DraftStep.tsx'
import { TicketOffer } from '../ticket/TicketOffer.tsx'
import { webSpeechRecognizer } from '../voice/recognizer.ts'
import { webSpeaker } from '../voice/speaker.ts'
import { CardStep } from './CardStep.tsx'
import { FinishButton } from './FinishButton.tsx'
import { StepHint } from './StepHint.tsx'
import { DemoCheckPicker, ResetProgressButton } from './DemoControls.tsx'
import { previous, START, type Diagnosis, type Step } from './flow.ts'
import { MechanicProvider, useMechanic } from './MechanicContext.tsx'
import { mechanicTheme } from './mechanicTheme.ts'
import { EMPTY_SETUP, type Setup } from './setup.ts'
import { SetupStep } from './SetupStep.tsx'
import { StandStep } from './StandStep.tsx'
import { StepBanner } from './StepBanner.tsx'
import { VehicleStep } from './VehicleStep.tsx'

type Props = { onLogout: () => void }

type SessionStep = Exclude<Step, { name: 'vehicle' }>

function DemoSwitch() {
  const { t } = useTranslation()
  const { demo, setDemoOn } = useMechanic()
  if (!demo.available) return null
  return (
    <MenuItem>
      <FormControlLabel
        control={
          <Switch checked={demo.on} onChange={(event) => void setDemoOn(event.target.checked)} />
        }
        label={t('demo.switch')}
      />
    </MenuItem>
  )
}

// Повторный показ тура: пункт меню закрывает меню и открывает карусель поверх текущего шага
function TourItem({ onOpen, closeMenu }: { onOpen: () => void; closeMenu: () => void }) {
  const { t } = useTranslation()
  return (
    <MenuItem
      onClick={() => {
        closeMenu()
        onOpen()
      }}
    >
      {t('tour.title')}
    </MenuItem>
  )
}

type SessionProps = {
  step: SessionStep
  go: (step: Step) => void
}

// Сбой записи или ML: диагноза нет, механик записывает снова в той же сессии

// Шаги одной сессии: разговор с агентом и подготовка живут, пока механик в этой сессии
function SessionSteps({ step, go }: SessionProps) {
  const { t } = useTranslation()
  const { markLimit, demo } = useMechanic()
  const diagnosis: Diagnosis = step.diagnosis
  const agent = useAgent({ sessionId: diagnosis.sessionId, onLimit: markLimit })
  const [setup, setSetup] = useState<Setup>(EMPTY_SETUP)
  const [demoCheck, setDemoCheck] = useState('')
  // Текст поля чата: голосовой ввод дописывает в него
  const [draftText, setDraftText] = useState('')
  const [recognizer] = useState(() => webSpeechRecognizer())
  const [speaker] = useState(() => webSpeaker())
  const chosen = demo.on ? demoCheck : ''

  if (step.name === 'card') {
    return (
      <CardStep
        diagnosis={diagnosis}
        onStart={() => go({ name: 'stand', diagnosis })}
        demoActions={
          demo.on && (
            <ResetProgressButton
              vehicleId={diagnosis.vehicle.vehicle_id}
              onReset={() =>
                go({ name: 'card', diagnosis: { ...diagnosis, vehicle: { ...diagnosis.vehicle, checks_left: true } } })
              }
            />
          )
        }
      />
    )
  }
  if (step.name === 'stand') {
    return (
      <StandStep diagnosis={diagnosis} setup={setup} onSetup={setSetup} onNext={() => go({ name: 'setup', diagnosis })} />
    )
  }
  if (step.name === 'setup') {
    return (
      <SetupStep
        diagnosis={diagnosis}
        setup={setup}
        onSetup={setSetup}
        demoCheck={chosen}
        onAnalyse={() => {
          void agent.send(chosen ? { kind: 'button', demoCheck: chosen } : { kind: 'button' })
          go({ name: 'result', diagnosis })
        }}
        demoPicker={
          demo.on && (
            <DemoCheckPicker vehicleId={diagnosis.vehicle.vehicle_id} value={demoCheck} onChange={setDemoCheck} />
          )
        }
      />
    )
  }
  if (step.name === 'result') {
    const last = [...agent.messages].reverse().find((message) => message.verdict)
    const kind = agent.running ? undefined : last?.verdict?.code.kind
    const failed = !agent.running && last?.verdict && (last.verdict.code.kind === 'failed' || last.verdict.code.retry_record)
    // Нормой и отклонением просмотр заканчивается: проверка уже сохранена, возврат к выбору ТС
    const canFinish = kind === 'normal' || kind === 'anomaly'
    // Предложение заявки: из вердикта или из ответа на пересборку черновика
    const offer = [...agent.messages].reverse().find((message) => message.ticket)?.ticket
    const offered = Boolean(offer?.offer) && !agent.running
    return (
      <Stack spacing={2}>
        <StepHint>{t('hint.result')}</StepHint>
        <AgentThread agent={agent} speaker={speaker} />
        {offered && offer && (
          <TicketOffer
            offer={offer}
            sessionId={diagnosis.sessionId}
            busy={agent.running}
            onConfirmed={() => go({ name: 'draft', diagnosis })}
            onRebuild={() => void agent.rebuild()}
          />
        )}
        <ChatInput
          disabled={agent.running}
          text={draftText}
          onText={setDraftText}
          onSend={(text, images) => void agent.send({ kind: 'chat', text, images })}
          recognizer={recognizer}
        />
        {canFinish && (
          <FinishButton
            main={!offered}
            label={t('verdict.finish')}
            sessionId={diagnosis.sessionId}
            onFinished={() => go({ name: 'vehicle', notice: t('verdict.saved') })}
          />
        )}
        {!failed && !offered && !canFinish && (
          <FinishButton main sessionId={diagnosis.sessionId} onFinished={() => go({ name: 'vehicle' })} />
        )}
        {failed && (
          <Button
            variant="contained"
            size="large"
            onClick={() => {
              setSetup({ ...setup, recorded: false })
              go({ name: 'setup', diagnosis })
            }}
          >
            {t('result.recordAgain')}
          </Button>
        )}
      </Stack>
    )
  }
  return <DraftStep diagnosis={diagnosis} onCreated={(notice) => go({ name: 'vehicle', notice })} />
}

function Steps({ onLogout }: Props) {
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>(START)
  // Тур при первом входе на устройстве
  const [tourOpen, setTourOpen] = useState(() => !tourSeen())
  const back = previous(step)

  return (
    <AppShell
      title={t(`steps.${step.name}`)}
      onBack={back ? () => setStep(back) : undefined}
      onLogout={onLogout}
      menuExtra={(closeMenu) => (
        <>
          <DemoSwitch />
          <TourItem onOpen={() => setTourOpen(true)} closeMenu={closeMenu} />
        </>
      )}
      banner={<StepBanner step={step} />}
      action={
        step.name !== 'vehicle' && (
          <FinishButton sessionId={step.diagnosis.sessionId} onFinished={() => setStep(START)} />
        )
      }
    >
      <OnboardingTour
        open={tourOpen}
        onClose={() => {
          markTourSeen()
          setTourOpen(false)
        }}
      />
      {step.name === 'vehicle' ? (
        <VehicleStep
          notice={step.notice}
          onChosen={(diagnosis) => setStep({ name: 'card', diagnosis })}
        />
      ) : (
        <SessionSteps key={step.diagnosis.sessionId} step={step} go={setStep} />
      )}
    </AppShell>
  )
}

export function MechanicApp({ onLogout }: Props) {
  return (
    <ThemeProvider theme={mechanicTheme}>
      <MechanicProvider>
        <Steps onLogout={onLogout} />
      </MechanicProvider>
    </ThemeProvider>
  )
}
