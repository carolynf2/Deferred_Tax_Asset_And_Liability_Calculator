import pandas as pd
import numpy as np
import sqlite3
import matplotlib.pyplot as plt
import seaborn as sns
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import json
import io
import base64

class DeferredTaxReporter:
    def __init__(self, db_path="deferred_tax.db"):
        self.db_path = db_path
        self.setup_plotting_style()
    
    def setup_plotting_style(self):
        """Setup consistent plotting style"""
        plt.style.use('default')
        sns.set_palette("husl")
        
    def generate_deferred_tax_summary_report(self, company_id: int, period_id: str) -> Dict[str, Any]:
        """
        Generate comprehensive deferred tax summary report
        
        Args:
            company_id: Company identifier
            period_id: Period identifier
        
        Returns:
            Complete summary report with data and visualizations
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get company information
            company_query = "SELECT * FROM companies WHERE id = ?"
            company_info = pd.read_sql_query(company_query, conn, params=[company_id]).iloc[0]
            
            # Get deferred tax balances
            balances_query = """
                SELECT dtb.*, btd.difference_type, btd.difference_category,
                       btd.estimated_reversal_date, coa.account_name, coa.account_type
                FROM deferred_tax_balances dtb
                JOIN book_tax_differences btd ON dtb.difference_id = btd.difference_id
                JOIN chart_of_accounts coa ON dtb.account_code = coa.account_code
                WHERE dtb.company_id = ? AND dtb.period_id = ?
                ORDER BY ABS(dtb.dta_amount - dtb.dtl_amount) DESC
            """
            balances_df = pd.read_sql_query(balances_query, conn, params=[company_id, period_id])
            
            # Calculate summary metrics
            summary_metrics = {
                'total_dta': round(balances_df['dta_amount'].sum(), 2),
                'total_dtl': round(balances_df['dtl_amount'].sum(), 2),
                'total_valuation_allowance': round(balances_df['valuation_allowance'].sum(), 2),
                'net_dta': round(balances_df['net_dta'].sum(), 2),
                'net_dtl': round(balances_df['net_dtl'].sum(), 2),
                'number_of_differences': len(balances_df),
                'temporary_differences_count': len(balances_df[balances_df['difference_category'] == 'Timing']),
                'average_tax_rate': round(balances_df['tax_rate_used'].mean() * 100, 2) if not balances_df.empty else 0
            }
            
            summary_metrics['net_position'] = summary_metrics['total_dta'] - summary_metrics['total_dtl']
            summary_metrics['net_after_valuation'] = summary_metrics['net_dta'] - summary_metrics['net_dtl']
            
            # Breakdown by difference type
            type_breakdown = balances_df.groupby('difference_type').agg({
                'dta_amount': 'sum',
                'dtl_amount': 'sum',
                'valuation_allowance': 'sum'
            }).round(2)
            
            # Breakdown by account type
            account_breakdown = balances_df.groupby('account_type').agg({
                'dta_amount': 'sum',
                'dtl_amount': 'sum'
            }).round(2)
            
            # Generate visualizations
            visualizations = self._create_summary_visualizations(balances_df, summary_metrics)
            
            # Reversal schedule analysis
            reversal_analysis = self._analyze_reversal_schedule(balances_df)
            
            # Risk assessment
            risk_assessment = self._assess_tax_risks(balances_df, summary_metrics)
            
            conn.close()
            
            return {
                'report_info': {
                    'company_name': company_info['company_name'],
                    'company_code': company_info['company_code'],
                    'period_id': period_id,
                    'report_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'currency': company_info['base_currency']
                },
                'summary_metrics': summary_metrics,
                'breakdown_by_type': type_breakdown.to_dict('index'),
                'breakdown_by_account': account_breakdown.to_dict('index'),
                'detailed_positions': balances_df.to_dict('records'),
                'reversal_analysis': reversal_analysis,
                'risk_assessment': risk_assessment,
                'visualizations': visualizations,
                'recommendations': self._generate_management_recommendations(summary_metrics, balances_df)
            }
            
        except Exception as e:
            conn.close()
            raise e
    
    def _create_summary_visualizations(self, balances_df: pd.DataFrame, 
                                     summary_metrics: Dict) -> Dict[str, str]:
        """Create visualization charts for the summary report"""
        visualizations = {}
        
        # 1. DTA vs DTL Comparison Chart
        fig1 = go.Figure(data=[
            go.Bar(name='Deferred Tax Assets', x=['DTA', 'DTL'], 
                  y=[summary_metrics['total_dta'], 0], marker_color='lightgreen'),
            go.Bar(name='Deferred Tax Liabilities', x=['DTA', 'DTL'], 
                  y=[0, summary_metrics['total_dtl']], marker_color='lightcoral')
        ])
        fig1.update_layout(
            title='Deferred Tax Assets vs Liabilities',
            xaxis_title='Type',
            yaxis_title='Amount ($)',
            barmode='group'
        )
        visualizations['dta_dtl_comparison'] = fig1.to_html(include_plotlyjs='cdn')
        
        # 2. Breakdown by Difference Type (Pie Chart)
        if not balances_df.empty:
            type_totals = balances_df.groupby('difference_type').agg({
                'dta_amount': 'sum',
                'dtl_amount': 'sum'
            })
            type_totals['net_amount'] = type_totals['dta_amount'] - type_totals['dtl_amount']
            type_totals['abs_amount'] = abs(type_totals['net_amount'])
            
            fig2 = px.pie(
                values=type_totals['abs_amount'],
                names=type_totals.index,
                title='Deferred Tax Positions by Difference Type'
            )
            visualizations['type_breakdown'] = fig2.to_html(include_plotlyjs='cdn')
        
        # 3. Reversal Timeline Analysis
        reversal_data = []
        current_year = datetime.now().year
        
        for _, balance in balances_df.iterrows():
            reversal_date = balance.get('estimated_reversal_date')
            if pd.notna(reversal_date):
                try:
                    reversal_year = datetime.strptime(reversal_date, '%Y-%m-%d').year
                    reversal_data.append({
                        'year': reversal_year,
                        'amount': balance['dta_amount'] - balance['dtl_amount'],
                        'type': balance['difference_type']
                    })
                except:
                    continue
        
        if reversal_data:
            reversal_df = pd.DataFrame(reversal_data)
            reversal_summary = reversal_df.groupby('year')['amount'].sum().reset_index()
            
            fig3 = px.bar(
                reversal_summary, 
                x='year', 
                y='amount',
                title='Projected Reversal Schedule by Year',
                labels={'amount': 'Net Reversal Amount ($)', 'year': 'Year'}
            )
            visualizations['reversal_schedule'] = fig3.to_html(include_plotlyjs='cdn')
        
        # 4. Valuation Allowance Analysis
        if summary_metrics['total_valuation_allowance'] > 0:
            va_data = balances_df[balances_df['valuation_allowance'] > 0]
            
            fig4 = px.bar(
                va_data,
                x='difference_type',
                y='valuation_allowance',
                title='Valuation Allowance by Difference Type',
                labels={'valuation_allowance': 'Valuation Allowance ($)'}
            )
            fig4.update_xaxes(tickangle=45)
            visualizations['valuation_allowance'] = fig4.to_html(include_plotlyjs='cdn')
        
        return visualizations
    
    def _analyze_reversal_schedule(self, balances_df: pd.DataFrame) -> Dict[str, Any]:
        """Analyze the timing of temporary difference reversals"""
        current_year = datetime.now().year
        reversal_analysis = {
            'total_reversals_tracked': 0,
            'reversals_by_year': {},
            'near_term_reversals': 0,  # Next 2 years
            'long_term_reversals': 0,  # Beyond 5 years
            'average_reversal_years': 0
        }
        
        reversal_years = []
        
        for _, balance in balances_df.iterrows():
            reversal_date = balance.get('estimated_reversal_date')
            if pd.notna(reversal_date):
                try:
                    reversal_dt = datetime.strptime(reversal_date, '%Y-%m-%d')
                    reversal_year = reversal_dt.year
                    years_from_now = reversal_year - current_year
                    
                    reversal_years.append(years_from_now)
                    reversal_analysis['total_reversals_tracked'] += 1
                    
                    if reversal_year not in reversal_analysis['reversals_by_year']:
                        reversal_analysis['reversals_by_year'][reversal_year] = {
                            'count': 0,
                            'total_amount': 0,
                            'dta_amount': 0,
                            'dtl_amount': 0
                        }
                    
                    year_data = reversal_analysis['reversals_by_year'][reversal_year]
                    year_data['count'] += 1
                    year_data['total_amount'] += abs(balance['dta_amount'] - balance['dtl_amount'])
                    year_data['dta_amount'] += balance['dta_amount']
                    year_data['dtl_amount'] += balance['dtl_amount']
                    
                    if years_from_now <= 2:
                        reversal_analysis['near_term_reversals'] += 1
                    elif years_from_now > 5:
                        reversal_analysis['long_term_reversals'] += 1
                        
                except:
                    continue
        
        if reversal_years:
            reversal_analysis['average_reversal_years'] = round(np.mean(reversal_years), 2)
        
        return reversal_analysis
    
    def _assess_tax_risks(self, balances_df: pd.DataFrame, summary_metrics: Dict) -> Dict[str, Any]:
        """Assess various tax risks in the deferred tax portfolio"""
        
        risk_assessment = {
            'overall_risk_level': 'Low',
            'risk_factors': [],
            'concentration_risks': {},
            'realization_risks': {},
            'timing_risks': {}
        }
        
        # Concentration risk analysis
        if not balances_df.empty:
            type_concentration = balances_df.groupby('difference_type').agg({
                'dta_amount': 'sum',
                'dtl_amount': 'sum'
            })
            type_concentration['net_amount'] = abs(type_concentration['dta_amount'] - type_concentration['dtl_amount'])
            
            total_positions = type_concentration['net_amount'].sum()
            if total_positions > 0:
                type_concentration['percentage'] = (type_concentration['net_amount'] / total_positions * 100).round(2)
                
                # Check for concentration (>40% in any single type)
                max_concentration = type_concentration['percentage'].max()
                if max_concentration > 40:
                    max_type = type_concentration['percentage'].idxmax()
                    risk_assessment['risk_factors'].append(
                        f"High concentration in {max_type} ({max_concentration:.1f}% of total positions)"
                    )
                    risk_assessment['overall_risk_level'] = 'Medium'
                
                risk_assessment['concentration_risks'] = type_concentration.to_dict('index')
        
        # Valuation allowance risks
        total_dta = summary_metrics['total_dta']
        valuation_allowance = summary_metrics['total_valuation_allowance']
        
        if total_dta > 0:
            va_percentage = (valuation_allowance / total_dta) * 100
            if va_percentage > 25:
                risk_assessment['risk_factors'].append(
                    f"High valuation allowance percentage ({va_percentage:.1f}%)"
                )
                risk_assessment['overall_risk_level'] = 'High'
            elif va_percentage > 10:
                risk_assessment['risk_factors'].append(
                    f"Moderate valuation allowance percentage ({va_percentage:.1f}%)"
                )
                if risk_assessment['overall_risk_level'] == 'Low':
                    risk_assessment['overall_risk_level'] = 'Medium'
            
            risk_assessment['realization_risks'] = {
                'valuation_allowance_percentage': round(va_percentage, 2),
                'net_realizable_dta': round(total_dta - valuation_allowance, 2)
            }
        
        # Net position risk
        net_position = summary_metrics['net_position']
        if abs(net_position) > 100000:  # Significant position
            position_type = 'DTA' if net_position > 0 else 'DTL'
            risk_assessment['risk_factors'].append(
                f"Large net {position_type} position of ${abs(net_position):,.2f}"
            )
        
        # Set overall risk level based on number of risk factors
        if len(risk_assessment['risk_factors']) >= 3:
            risk_assessment['overall_risk_level'] = 'High'
        elif len(risk_assessment['risk_factors']) >= 1 and risk_assessment['overall_risk_level'] == 'Low':
            risk_assessment['overall_risk_level'] = 'Medium'
        
        return risk_assessment
    
    def _generate_management_recommendations(self, summary_metrics: Dict, 
                                           balances_df: pd.DataFrame) -> List[Dict[str, str]]:
        """Generate management recommendations based on deferred tax analysis"""
        recommendations = []
        
        # Net DTA position recommendations
        net_position = summary_metrics['net_position']
        if net_position > 50000:
            recommendations.append({
                'category': 'Tax Planning',
                'priority': 'Medium',
                'recommendation': 'Consider tax strategies to accelerate the utilization of deferred tax assets',
                'details': f'Net DTA position of ${net_position:,.2f} presents opportunities for tax optimization'
            })
        
        # Valuation allowance recommendations
        va_amount = summary_metrics['total_valuation_allowance']
        total_dta = summary_metrics['total_dta']
        
        if va_amount > 0 and total_dta > 0:
            va_percentage = (va_amount / total_dta) * 100
            if va_percentage > 15:
                recommendations.append({
                    'category': 'Valuation Allowance',
                    'priority': 'High',
                    'recommendation': 'Review valuation allowance assumptions and supporting evidence',
                    'details': f'Current valuation allowance of {va_percentage:.1f}% may indicate realization concerns'
                })
        
        # Concentration risk recommendations
        if not balances_df.empty:
            type_analysis = balances_df.groupby('difference_type')['dta_amount'].sum()
            if len(type_analysis) > 0:
                max_type_amount = type_analysis.max()
                total_dta_by_type = type_analysis.sum()
                
                if total_dta_by_type > 0 and (max_type_amount / total_dta_by_type) > 0.4:
                    max_type = type_analysis.idxmax()
                    recommendations.append({
                        'category': 'Risk Management',
                        'priority': 'Medium',
                        'recommendation': f'Monitor concentration risk in {max_type} positions',
                        'details': 'Consider diversifying temporary difference types to reduce concentration risk'
                    })
        
        # Timing recommendations
        current_year = datetime.now().year
        near_term_reversals = 0
        
        for _, balance in balances_df.iterrows():
            reversal_date = balance.get('estimated_reversal_date')
            if pd.notna(reversal_date):
                try:
                    reversal_year = datetime.strptime(reversal_date, '%Y-%m-%d').year
                    if reversal_year <= current_year + 2:
                        near_term_reversals += 1
                except:
                    continue
        
        if near_term_reversals > len(balances_df) * 0.5:  # More than 50% reverse in 2 years
            recommendations.append({
                'category': 'Timing Management',
                'priority': 'Medium',
                'recommendation': 'Prepare for significant near-term reversals of temporary differences',
                'details': f'{near_term_reversals} positions expected to reverse within 2 years'
            })
        
        return recommendations
    
    def generate_tax_provision_report(self, company_id: int, period_id: str) -> Dict[str, Any]:
        """Generate comprehensive tax provision report"""
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get tax provision data
            provision_query = """
                SELECT * FROM tax_provision 
                WHERE company_id = ? AND period_id = ?
            """
            provision_df = pd.read_sql_query(provision_query, conn, params=[company_id, period_id])
            
            if provision_df.empty:
                return {'error': 'No tax provision data found for the specified period'}
            
            provision_data = provision_df.iloc[0]
            
            # Get rate reconciliation data
            reconciliation_query = """
                SELECT * FROM rate_reconciliation 
                WHERE company_id = ? AND period_id = ?
                ORDER BY rate_impact DESC
            """
            reconciliation_df = pd.read_sql_query(reconciliation_query, conn, params=[company_id, period_id])
            
            # Calculate key metrics
            pretax_income = provision_data['pretax_book_income']
            total_provision = provision_data['total_tax_provision']
            effective_rate = provision_data['effective_tax_rate']
            statutory_rate = provision_data['statutory_tax_rate']
            
            # Create visualizations
            provision_visualizations = self._create_provision_visualizations(
                provision_data, reconciliation_df
            )
            
            conn.close()
            
            return {
                'report_info': {
                    'period_id': period_id,
                    'company_id': company_id,
                    'report_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                },
                'provision_summary': {
                    'pretax_book_income': round(pretax_income, 2),
                    'current_tax_expense': round(provision_data['current_tax_expense'], 2),
                    'deferred_tax_expense_benefit': round(provision_data['deferred_tax_expense_benefit'], 2),
                    'total_tax_provision': round(total_provision, 2),
                    'effective_tax_rate': round(effective_rate, 2),
                    'statutory_tax_rate': round(statutory_rate, 2),
                    'rate_difference': round(effective_rate - statutory_rate, 2)
                },
                'book_tax_differences': {
                    'permanent_differences': round(provision_data['permanent_differences'], 2),
                    'temporary_differences': round(provision_data['temporary_differences'], 2),
                    'taxable_income': round(provision_data['taxable_income'], 2)
                },
                'rate_reconciliation': reconciliation_df.to_dict('records') if not reconciliation_df.empty else [],
                'visualizations': provision_visualizations,
                'analysis': self._analyze_provision_trends(provision_data)
            }
            
        except Exception as e:
            conn.close()
            raise e
    
    def _create_provision_visualizations(self, provision_data: pd.Series, 
                                       reconciliation_df: pd.DataFrame) -> Dict[str, str]:
        """Create visualizations for tax provision report"""
        visualizations = {}
        
        # 1. Current vs Deferred Tax Components
        fig1 = go.Figure(data=[
            go.Bar(
                name='Tax Components',
                x=['Current Tax', 'Deferred Tax', 'Total Provision'],
                y=[
                    provision_data['current_tax_expense'],
                    provision_data['deferred_tax_expense_benefit'], 
                    provision_data['total_tax_provision']
                ],
                marker_color=['lightblue', 'lightgreen', 'navy']
            )
        ])
        fig1.update_layout(
            title='Tax Provision Components',
            xaxis_title='Component',
            yaxis_title='Amount ($)',
            showlegend=False
        )
        visualizations['provision_components'] = fig1.to_html(include_plotlyjs='cdn')
        
        # 2. Effective vs Statutory Rate Comparison
        fig2 = go.Figure(data=[
            go.Bar(
                name='Tax Rates',
                x=['Statutory Rate', 'Effective Rate'],
                y=[provision_data['statutory_tax_rate'], provision_data['effective_tax_rate']],
                marker_color=['lightcoral', 'lightgreen']
            )
        ])
        fig2.update_layout(
            title='Statutory vs Effective Tax Rate (%)',
            xaxis_title='Rate Type',
            yaxis_title='Rate (%)',
            showlegend=False
        )
        visualizations['rate_comparison'] = fig2.to_html(include_plotlyjs='cdn')
        
        # 3. Rate Reconciliation (if data available)
        if not reconciliation_df.empty:
            fig3 = px.waterfall(
                reconciliation_df,
                x='reconciliation_item',
                y='rate_impact',
                title='Tax Rate Reconciliation',
                labels={'rate_impact': 'Rate Impact (%)', 'reconciliation_item': 'Item'}
            )
            fig3.update_xaxes(tickangle=45)
            visualizations['rate_reconciliation'] = fig3.to_html(include_plotlyjs='cdn')
        
        return visualizations
    
    def _analyze_provision_trends(self, provision_data: pd.Series) -> Dict[str, Any]:
        """Analyze tax provision trends and provide insights"""
        
        effective_rate = provision_data['effective_tax_rate']
        statutory_rate = provision_data['statutory_tax_rate']
        rate_variance = effective_rate - statutory_rate
        
        analysis = {
            'rate_variance_analysis': {
                'variance_percentage': round(rate_variance, 2),
                'variance_classification': self._classify_rate_variance(rate_variance),
                'primary_drivers': []
            },
            'provision_efficiency': {
                'current_vs_deferred_ratio': 0,
                'assessment': ''
            },
            'key_insights': []
        }
        
        # Rate variance analysis
        if abs(rate_variance) > 2:
            if rate_variance > 0:
                analysis['key_insights'].append(
                    f"Effective rate exceeds statutory rate by {rate_variance:.2f}pp - investigate permanent differences"
                )
            else:
                analysis['key_insights'].append(
                    f"Effective rate below statutory rate by {abs(rate_variance):.2f}pp - may indicate tax benefits"
                )
        
        # Current vs deferred analysis
        current_tax = provision_data['current_tax_expense']
        deferred_tax = provision_data['deferred_tax_expense_benefit']
        
        if current_tax != 0:
            ratio = deferred_tax / current_tax
            analysis['provision_efficiency']['current_vs_deferred_ratio'] = round(ratio, 2)
            
            if abs(ratio) > 0.5:
                analysis['key_insights'].append(
                    "Significant deferred tax component - monitor timing difference reversals"
                )
        
        return analysis
    
    def _classify_rate_variance(self, variance: float) -> str:
        """Classify the magnitude of rate variance"""
        abs_variance = abs(variance)
        
        if abs_variance <= 1:
            return "Minimal variance - within normal range"
        elif abs_variance <= 3:
            return "Moderate variance - review permanent differences"
        elif abs_variance <= 5:
            return "Significant variance - detailed analysis required"
        else:
            return "Material variance - investigate all components"
    
    def export_to_excel(self, report_data: Dict, filename: str):
        """Export report data to Excel format"""
        try:
            with pd.ExcelWriter(filename, engine='xlsxwriter') as writer:
                # Summary sheet
                if 'summary_metrics' in report_data:
                    summary_df = pd.DataFrame([report_data['summary_metrics']])
                    summary_df.to_excel(writer, sheet_name='Summary', index=False)
                
                # Detailed positions
                if 'detailed_positions' in report_data:
                    positions_df = pd.DataFrame(report_data['detailed_positions'])
                    positions_df.to_excel(writer, sheet_name='Detailed Positions', index=False)
                
                # Breakdowns
                if 'breakdown_by_type' in report_data:
                    type_df = pd.DataFrame(report_data['breakdown_by_type']).T
                    type_df.to_excel(writer, sheet_name='Breakdown by Type')
                
                if 'breakdown_by_account' in report_data:
                    account_df = pd.DataFrame(report_data['breakdown_by_account']).T
                    account_df.to_excel(writer, sheet_name='Breakdown by Account')
                
                # Recommendations
                if 'recommendations' in report_data:
                    rec_df = pd.DataFrame(report_data['recommendations'])
                    rec_df.to_excel(writer, sheet_name='Recommendations', index=False)
            
            return True
            
        except Exception as e:
            print(f"Error exporting to Excel: {e}")
            return False
    
    def export_to_csv(self, report_data: Dict) -> str:
        """Export key report data to CSV format"""
        output = io.StringIO()
        
        # Export detailed positions if available
        if 'detailed_positions' in report_data:
            positions_df = pd.DataFrame(report_data['detailed_positions'])
            positions_df.to_csv(output, index=False)
        
        return output.getvalue()

if __name__ == "__main__":
    # Example usage
    reporter = DeferredTaxReporter()
    report = reporter.generate_deferred_tax_summary_report(1, "2024Q4")
    print(json.dumps(report['summary_metrics'], indent=2))