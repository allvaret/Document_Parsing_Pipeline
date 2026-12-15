import type { HeuristicSummary } from '../../api/types'
import { t, tf } from '../../i18n/pt'

type Investee = HeuristicSummary['investidas'][number]

/** Ordem de leitura de "quem rende mais": maior participação primeiro; sem participação, por último. */
function byShare(a: Investee, b: Investee): number {
  return (b.participacao ?? -Infinity) - (a.participacao ?? -Infinity)
}

/**
 * Empresas investidas: o que a holding tem "dentro". Só aparece quando o relatório foi marcado como
 * holding e há investidas. Os valores são a CONTRIBUIÇÃO de cada uma ao resultado da holding
 * (equivalência patrimonial), não o lucro próprio da investida; o texto avisa disso.
 */
export function InvesteesBlock({ content, company }: { content: HeuristicSummary; company: string }) {
  const investees = [...content.investidas].sort(byShare)
  if (!content.holding.marcada || investees.length === 0) return null
  const origin = investees[0].origem
  return (
    <section aria-labelledby="investidas-titulo">
      <h2 id="investidas-titulo" className="font-serif text-2xl font-semibold">
        {tf('report.investeesTitle', { name: company })}
      </h2>
      <p className="mt-1 text-sm text-ink-soft">{tf('report.investeesNote', { origin })}</p>
      <div className="mt-3 overflow-x-auto rounded-sm border border-rule">
        <table className="w-full min-w-[32rem] border-collapse text-left tabular-nums">
          <caption className="sr-only">{tf('report.investeesTitle', { name: company })}</caption>
          <thead className="bg-paper-deep text-sm">
            <tr>
              <th scope="col" className="px-4 py-2 font-semibold">{t('report.colInvestee')}</th>
              <th scope="col" className="px-4 py-2 text-right font-semibold">{t('report.colContribution')}</th>
              <th scope="col" className="px-4 py-2 text-right font-semibold">{t('report.colVariation')}</th>
              <th scope="col" className="px-4 py-2 text-right font-semibold">{t('report.colShare')}</th>
              <th scope="col" className="px-4 py-2 font-semibold">{t('report.colPeriod')}</th>
            </tr>
          </thead>
          <tbody>
            {investees.map((inv) => {
              const ind = inv.indicadores[0]
              return (
                <tr key={inv.nome} className="border-t border-rule">
                  <th scope="row" className="px-4 py-2 font-medium">{inv.nome}</th>
                  <td className="px-4 py-2 text-right">{ind?.valor ?? '—'}</td>
                  <td className="px-4 py-2 text-right">{ind?.variacao ?? '—'}</td>
                  <td className="px-4 py-2 text-right">
                    {inv.participacao === null || inv.participacao === undefined
                      ? '—'
                      : `${inv.participacao.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`}
                  </td>
                  <td className="px-4 py-2">{ind?.periodo ?? '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
