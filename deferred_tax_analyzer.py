import pandas as pd
import numpy as np
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
import json
from collections import defaultdict

class DeferredTaxAnalyzer:
    def __init__(self, db_path="deferred_tax.db"):
        self.db_path = db_path
    
    def identify_book_tax_differences(self, company_id: int, period_id: str, 
                                    account_data: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
        """
        Identify and categorize book-tax differences from account data
        
        Args:
            company_id: Company identifier
            period_id: Period identifier
            account_data: Dictionary with account codes as keys and {'book': amount, 'tax': amount} as values
        
        Returns:
            List of identified differences with categorization
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get chart of accounts information
            accounts_query = """
                SELECT account_code, account_name, account_type, book_treatment, 
                       tax_treatment, temporary_difference_type, reversing_pattern
                FROM chart_of_accounts 
                WHERE is_active = 1
            """
            accounts_df = pd.read_sql_query(accounts_query, conn)
            accounts_dict = accounts_df.set_index('account_code').to_dict('index')
            
            differences = []
            
            for account_code, amounts in account_data.items():
                if account_code not in accounts_dict:
                    continue
                
                account_info = accounts_dict[account_code]
                book_amount = amounts.get('book', 0.0)
                tax_amount = amounts.get('tax', 0.0)
                difference_amount = book_amount - tax_amount
                
                # Skip if no meaningful difference
                if abs(difference_amount) < 1.0:
                    continue
                
                # Categorize the difference
                difference_analysis = self._categorize_difference(
                    account_code, account_info, book_amount, tax_amount, difference_amount
                )
                
                differences.append({
                    'account_code': account_code,
                    'account_name': account_info['account_name'],
                    'account_type': account_info['account_type'],
                    'book_amount': book_amount,
                    'tax_amount': tax_amount,
                    'difference_amount': difference_amount,
                    'difference_type': difference_analysis['type'],
                    'difference_category': difference_analysis['category'],
                    'is_temporary': difference_analysis['is_temporary'],
                    'is_permanent': difference_analysis['is_permanent'],
                    'reversal_pattern': difference_analysis['reversal_pattern'],
                    'estimated_reversal_years': difference_analysis['estimated_reversal_years'],
                    'analysis_notes': difference_analysis['notes']
                })
            
            conn.close()
            return differences
            
        except Exception as e:
            conn.close()
            raise e
    
    def _categorize_difference(self, account_code: str, account_info: Dict, 
                             book_amount: float, tax_amount: float, difference_amount: float) -> Dict[str, Any]:
        """Categorize a book-tax difference based on account characteristics and amounts"""
        
        account_type = account_info.get('account_type', '')
        book_treatment = account_info.get('book_treatment', '')
        tax_treatment = account_info.get('tax_treatment', '')
        temp_diff_type = account_info.get('temporary_difference_type', '')
        
        # Default categorization
        analysis = {
            'type': 'Unknown',
            'category': 'Timing',
            'is_temporary': True,
            'is_permanent': False,
            'reversal_pattern': 'Linear',
            'estimated_reversal_years': 5,
            'notes': ''
        }
        
        # Depreciation differences
        if 'depreciation' in temp_diff_type.lower() or 'Fixed Asset' in account_type:
            if difference_amount > 0:  # Book > Tax (tax accelerated)
                analysis.update({
                    'type': 'Depreciation - Tax Accelerated',
                    'category': 'Timing',
                    'is_temporary': True,
                    'reversal_pattern': 'Declining',
                    'estimated_reversal_years': self._estimate_asset_life(account_code),
                    'notes': 'Tax depreciation exceeds book depreciation; will reverse as tax depreciation slows'
                })
            else:  # Book < Tax (book accelerated)
                analysis.update({
                    'type': 'Depreciation - Book Accelerated',
                    'category': 'Timing',
                    'is_temporary': True,
                    'reversal_pattern': 'Linear',
                    'estimated_reversal_years': self._estimate_asset_life(account_code),
                    'notes': 'Book depreciation exceeds tax depreciation; will reverse over remaining asset life'
                })
        
        # Accrual vs Cash differences
        elif 'accrual' in book_treatment.lower() and 'cash' in tax_treatment.lower():
            if difference_amount < 0:  # Book < Tax (typical for accruals)
                analysis.update({
                    'type': 'Accrual vs Cash Timing',
                    'category': 'Timing',
                    'is_temporary': True,
                    'reversal_pattern': 'Linear',
                    'estimated_reversal_years': 1,
                    'notes': 'Book accrual not yet deductible for tax; will reverse when paid'
                })
        
        # Reserve differences  
        elif 'reserve' in temp_diff_type.lower() or 'Reserve' in account_info.get('account_name', ''):
            analysis.update({
                'type': f"{temp_diff_type} Reserve",
                'category': 'Timing',
                'is_temporary': True,
                'reversal_pattern': 'Variable',
                'estimated_reversal_years': self._estimate_reserve_reversal_period(temp_diff_type),
                'notes': f'Book reserve not deductible until utilized; reversal depends on {temp_diff_type.lower()} usage'
            })
        
        # Stock compensation differences
        elif 'stock' in temp_diff_type.lower() or 'compensation' in temp_diff_type.lower():
            analysis.update({
                'type': 'Stock-Based Compensation',
                'category': 'Timing',
                'is_temporary': True,
                'reversal_pattern': 'Variable',
                'estimated_reversal_years': 3,
                'notes': 'Difference between book expense and tax deduction; reverses at exercise/vesting'
            })
        
        # Revenue recognition differences
        elif 'revenue' in temp_diff_type.lower():
            analysis.update({
                'type': 'Revenue Recognition Timing',
                'category': 'Timing', 
                'is_temporary': True,
                'reversal_pattern': 'Linear',
                'estimated_reversal_years': 2,
                'notes': 'Timing difference between book and tax revenue recognition'
            })
        
        # Permanent differences
        elif temp_diff_type.lower() == 'permanent':
            analysis.update({
                'type': self._identify_permanent_type(account_code, account_info),
                'category': 'Permanent',
                'is_temporary': False,
                'is_permanent': True,
                'reversal_pattern': 'Never',
                'estimated_reversal_years': 0,
                'notes': 'Permanent difference that will never reverse'
            })
        
        # Pension and OPEB differences
        elif 'pension' in temp_diff_type.lower():
            analysis.update({
                'type': 'Pension/OPEB Timing',
                'category': 'Timing',
                'is_temporary': True,
                'reversal_pattern': 'Long-term',
                'estimated_reversal_years': 10,
                'notes': 'Pension accounting vs funding timing difference'
            })
        
        # Amortization differences
        elif 'amortization' in temp_diff_type.lower():
            analysis.update({
                'type': 'Amortization Timing',
                'category': 'Timing',
                'is_temporary': True,
                'reversal_pattern': 'Linear',
                'estimated_reversal_years': 15,  # Typical for Section 197 intangibles
                'notes': 'Book vs tax amortization timing difference'
            })
        
        # Default handling for other differences
        else:
            analysis.update({
                'type': f"Other - {temp_diff_type or 'Unclassified'}",
                'notes': f'Requires manual analysis - {book_treatment} vs {tax_treatment}'
            })
        
        return analysis
    
    def _identify_permanent_type(self, account_code: str, account_info: Dict) -> str:
        """Identify the specific type of permanent difference"""
        account_name = account_info.get('account_name', '').lower()
        
        if 'tax-exempt' in account_name or 'municipal' in account_name:
            return 'Tax-Exempt Income'
        elif 'meal' in account_name or 'entertainment' in account_name:
            return 'Meals & Entertainment Limitation'
        elif 'life insurance' in account_name:
            return 'Life Insurance Proceeds'
        elif 'fine' in account_name or 'penalty' in account_name:
            return 'Fines and Penalties'
        elif 'goodwill' in account_name:
            return 'Goodwill Impairment'
        else:
            return 'Other Permanent Difference'
    
    def _estimate_asset_life(self, account_code: str) -> int:
        """Estimate asset life based on account code or type"""
        # This could be enhanced with actual asset data
        asset_life_mapping = {
            '1500': 10,  # General PPE
            '1510': 10,  # Accumulated depreciation
            '1520': 7,   # Machinery & Equipment
            '1530': 39,  # Buildings
            '1540': 5,   # Vehicles
            '1550': 3,   # Computer Equipment
        }
        return asset_life_mapping.get(account_code, 7)  # Default 7 years
    
    def _estimate_reserve_reversal_period(self, reserve_type: str) -> int:
        """Estimate reversal period for different types of reserves"""
        reserve_periods = {
            'warranty': 3,
            'bad debt': 2,
            'litigation': 5,
            'environmental': 10,
            'restructuring': 2,
            'asset retirement': 20
        }
        
        for reserve_key, period in reserve_periods.items():
            if reserve_key in reserve_type.lower():
                return period
        
        return 3  # Default 3 years
    
    def analyze_deferred_tax_trends(self, company_id: int, periods: List[str]) -> Dict[str, Any]:
        """
        Analyze trends in deferred tax positions across multiple periods
        
        Args:
            company_id: Company identifier
            periods: List of period identifiers to analyze
        
        Returns:
            Comprehensive trend analysis
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get deferred tax balances for all periods
            period_placeholders = ','.join(['?' for _ in periods])
            query = f"""
                SELECT period_id, account_code, difference_type,
                       SUM(dta_amount) as total_dta,
                       SUM(dtl_amount) as total_dtl,
                       SUM(valuation_allowance) as total_valuation_allowance
                FROM deferred_tax_balances 
                WHERE company_id = ? AND period_id IN ({period_placeholders})
                GROUP BY period_id, account_code, difference_type
                ORDER BY period_id, account_code
            """
            
            balances_df = pd.read_sql_query(query, conn, params=[company_id] + periods)
            
            if balances_df.empty:
                return {'error': 'No deferred tax data found for specified periods'}
            
            # Calculate period-over-period changes
            trend_analysis = {
                'periods_analyzed': periods,
                'summary_by_period': {},
                'changes_by_period': {},
                'difference_type_trends': {},
                'net_position_trend': [],
                'key_insights': []
            }
            
            # Summary by period
            period_summaries = balances_df.groupby('period_id').agg({
                'total_dta': 'sum',
                'total_dtl': 'sum', 
                'total_valuation_allowance': 'sum'
            }).round(2)
            
            for period in period_summaries.index:
                period_data = period_summaries.loc[period]
                net_position = period_data['total_dta'] - period_data['total_dtl']
                
                trend_analysis['summary_by_period'][period] = {
                    'total_dta': float(period_data['total_dta']),
                    'total_dtl': float(period_data['total_dtl']),
                    'valuation_allowance': float(period_data['total_valuation_allowance']),
                    'net_position': round(net_position, 2),
                    'net_dta_after_valuation': round(period_data['total_dta'] - period_data['total_valuation_allowance'], 2)
                }
                
                trend_analysis['net_position_trend'].append({
                    'period': period,
                    'net_position': round(net_position, 2)
                })
            
            # Calculate changes between consecutive periods
            sorted_periods = sorted(periods)
            for i in range(1, len(sorted_periods)):
                prev_period = sorted_periods[i-1]
                curr_period = sorted_periods[i]
                
                if prev_period in trend_analysis['summary_by_period'] and curr_period in trend_analysis['summary_by_period']:
                    prev_data = trend_analysis['summary_by_period'][prev_period]
                    curr_data = trend_analysis['summary_by_period'][curr_period]
                    
                    trend_analysis['changes_by_period'][f"{prev_period}_to_{curr_period}"] = {
                        'dta_change': round(curr_data['total_dta'] - prev_data['total_dta'], 2),
                        'dtl_change': round(curr_data['total_dtl'] - prev_data['total_dtl'], 2),
                        'net_change': round(curr_data['net_position'] - prev_data['net_position'], 2),
                        'valuation_allowance_change': round(curr_data['valuation_allowance'] - prev_data['valuation_allowance'], 2)
                    }
            
            # Analyze trends by difference type
            diff_type_trends = balances_df.groupby(['difference_type', 'period_id']).agg({
                'total_dta': 'sum',
                'total_dtl': 'sum'
            }).round(2)
            
            for diff_type in diff_type_trends.index.get_level_values(0).unique():
                type_data = diff_type_trends.loc[diff_type]
                trend_analysis['difference_type_trends'][diff_type] = type_data.to_dict('index')
            
            # Generate key insights
            insights = self._generate_trend_insights(trend_analysis)
            trend_analysis['key_insights'] = insights
            
            conn.close()
            return trend_analysis
            
        except Exception as e:
            conn.close()
            raise e
    
    def _generate_trend_insights(self, trend_analysis: Dict) -> List[str]:
        """Generate key insights from trend analysis"""
        insights = []
        
        # Analyze net position trend
        net_positions = [item['net_position'] for item in trend_analysis['net_position_trend']]
        
        if len(net_positions) >= 2:
            if net_positions[-1] > net_positions[0]:
                insights.append("Net deferred tax position has improved over the analyzed periods")
            elif net_positions[-1] < net_positions[0]:
                insights.append("Net deferred tax position has deteriorated over the analyzed periods")
            else:
                insights.append("Net deferred tax position has remained relatively stable")
        
        # Analyze changes
        changes = trend_analysis.get('changes_by_period', {})
        for period_change, change_data in changes.items():
            if abs(change_data['net_change']) > 10000:  # Significant change threshold
                direction = "increased" if change_data['net_change'] > 0 else "decreased"
                insights.append(f"Significant net position change: {direction} by ${abs(change_data['net_change']):,.2f} in {period_change}")
        
        # Analyze valuation allowance trends
        summaries = trend_analysis.get('summary_by_period', {})
        if summaries:
            val_allowances = [data['valuation_allowance'] for data in summaries.values()]
            if any(va > 0 for va in val_allowances):
                insights.append("Valuation allowance required on deferred tax assets - monitor realization likelihood")
        
        return insights
    
    def perform_valuation_allowance_analysis(self, company_id: int, period_id: str) -> Dict[str, Any]:
        """
        Perform comprehensive valuation allowance analysis for DTAs
        
        Args:
            company_id: Company identifier
            period_id: Period identifier
        
        Returns:
            Valuation allowance analysis and recommendations
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get DTA balances requiring analysis
            query = """
                SELECT dtb.*, btd.difference_type, btd.estimated_reversal_date,
                       btd.reversal_pattern, coa.account_name
                FROM deferred_tax_balances dtb
                JOIN book_tax_differences btd ON dtb.difference_id = btd.difference_id
                JOIN chart_of_accounts coa ON dtb.account_code = coa.account_code
                WHERE dtb.company_id = ? AND dtb.period_id = ? AND dtb.dta_amount > 0
                ORDER BY dtb.dta_amount DESC
            """
            
            dta_df = pd.read_sql_query(query, conn, params=[company_id, period_id])
            
            if dta_df.empty:
                return {'error': 'No deferred tax assets found for analysis'}
            
            # Analyze each DTA for valuation allowance needs
            analysis_results = {
                'period_id': period_id,
                'company_id': company_id,
                'total_dta_analyzed': len(dta_df),
                'total_dta_amount': round(dta_df['dta_amount'].sum(), 2),
                'individual_analyses': [],
                'summary_recommendation': {},
                'evidence_analysis': {
                    'positive_evidence': [],
                    'negative_evidence': []
                }
            }
            
            total_recommended_allowance = 0.0
            
            for _, dta in dta_df.iterrows():
                individual_analysis = self._analyze_individual_dta_realization(dta)
                analysis_results['individual_analyses'].append(individual_analysis)
                
                if individual_analysis['recommended_allowance_amount'] > 0:
                    total_recommended_allowance += individual_analysis['recommended_allowance_amount']
            
            # Overall recommendation
            total_dta = analysis_results['total_dta_amount']
            allowance_percentage = (total_recommended_allowance / total_dta * 100) if total_dta > 0 else 0
            
            analysis_results['summary_recommendation'] = {
                'total_valuation_allowance_recommended': round(total_recommended_allowance, 2),
                'allowance_percentage': round(allowance_percentage, 2),
                'net_realizable_dta': round(total_dta - total_recommended_allowance, 2),
                'overall_assessment': self._determine_overall_realization_assessment(allowance_percentage)
            }
            
            # Evidence analysis
            evidence = self._compile_realization_evidence(company_id, period_id)
            analysis_results['evidence_analysis'] = evidence
            
            conn.close()
            return analysis_results
            
        except Exception as e:
            conn.close()
            raise e
    
    def _analyze_individual_dta_realization(self, dta: pd.Series) -> Dict[str, Any]:
        """Analyze realization likelihood for an individual DTA"""
        
        dta_amount = float(dta['dta_amount'])
        difference_type = dta['difference_type']
        reversal_date = dta.get('estimated_reversal_date')
        reversal_pattern = dta.get('reversal_pattern')
        
        # Base realization assessment by type
        realization_factors = {
            'Depreciation': {'likelihood': 0.95, 'reasoning': 'Highly predictable reversal pattern'},
            'Warranty Reserve': {'likelihood': 0.90, 'reasoning': 'Operational reversal tied to product sales'},
            'Bad Debt Reserve': {'likelihood': 0.85, 'reasoning': 'Historical collection patterns support realization'},
            'Stock Compensation': {'likelihood': 0.75, 'reasoning': 'Dependent on employee exercise behavior'},
            'Revenue Recognition': {'likelihood': 0.90, 'reasoning': 'Contract-based reversal pattern'},
            'Pension': {'likelihood': 0.70, 'reasoning': 'Long-term uncertain funding requirements'},
            'Accrual vs Cash': {'likelihood': 0.95, 'reasoning': 'Short-term operational reversals'}
        }
        
        # Get base assessment
        for key, factors in realization_factors.items():
            if key.lower() in difference_type.lower():
                base_likelihood = factors['likelihood']
                base_reasoning = factors['reasoning']
                break
        else:
            base_likelihood = 0.80  # Default
            base_reasoning = 'Standard assessment for timing differences'
        
        # Adjust for reversal timing
        timing_adjustment = 0.0
        if reversal_date:
            try:
                reversal_dt = datetime.strptime(reversal_date, '%Y-%m-%d')
                years_to_reversal = (reversal_dt - datetime.now()).days / 365.25
                
                if years_to_reversal <= 1:
                    timing_adjustment = 0.05  # Boost for near-term reversal
                elif years_to_reversal > 10:
                    timing_adjustment = -0.15  # Penalty for long-term reversal
                elif years_to_reversal > 5:
                    timing_adjustment = -0.05  # Minor penalty for medium-term
            except:
                years_to_reversal = 5  # Default assumption
        
        # Final likelihood calculation
        final_likelihood = max(0.0, min(1.0, base_likelihood + timing_adjustment))
        recommended_allowance_rate = 1.0 - final_likelihood
        recommended_allowance_amount = dta_amount * recommended_allowance_rate
        
        return {
            'difference_id': dta['difference_id'],
            'account_code': dta['account_code'],
            'account_name': dta.get('account_name', ''),
            'difference_type': difference_type,
            'dta_amount': dta_amount,
            'base_realization_likelihood': round(base_likelihood * 100, 2),
            'timing_adjustment': round(timing_adjustment * 100, 2),
            'final_realization_likelihood': round(final_likelihood * 100, 2),
            'recommended_allowance_rate': round(recommended_allowance_rate * 100, 2),
            'recommended_allowance_amount': round(recommended_allowance_amount, 2),
            'reasoning': base_reasoning,
            'reversal_timeframe': reversal_date,
            'assessment_date': datetime.now().strftime('%Y-%m-%d')
        }
    
    def _determine_overall_realization_assessment(self, allowance_percentage: float) -> str:
        """Determine overall realization assessment based on allowance percentage"""
        if allowance_percentage <= 5:
            return "Excellent - DTAs highly likely to be realized"
        elif allowance_percentage <= 15:
            return "Good - DTAs likely to be realized with minimal risk"
        elif allowance_percentage <= 30:
            return "Moderate - Some uncertainty in DTA realization"
        elif allowance_percentage <= 50:
            return "Concerning - Significant uncertainty in DTA realization" 
        else:
            return "Poor - Substantial doubt about DTA realization"
    
    def _compile_realization_evidence(self, company_id: int, period_id: str) -> Dict[str, List[str]]:
        """Compile positive and negative evidence for DTA realization"""
        
        # This would typically analyze actual company data
        # For demonstration, we'll provide standard evidence categories
        
        positive_evidence = [
            "Strong operating performance and profitability trends",
            "Consistent generation of taxable income in recent periods",
            "Predictable reversal patterns for temporary differences",
            "Strong cash flow generation supporting tax obligations",
            "Conservative management approach to tax positions"
        ]
        
        negative_evidence = [
            "Extended reversal periods for some temporary differences",
            "Uncertainty in market conditions affecting future profitability",
            "Regulatory changes that could impact timing of reversals",
            "Concentration of DTAs in specific difference types"
        ]
        
        return {
            'positive_evidence': positive_evidence,
            'negative_evidence': negative_evidence
        }
    
    def generate_tax_planning_recommendations(self, company_id: int, period_id: str) -> List[Dict[str, Any]]:
        """
        Generate tax planning recommendations based on deferred tax analysis
        
        Args:
            company_id: Company identifier
            period_id: Period identifier
        
        Returns:
            List of tax planning recommendations
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get current deferred tax position
            query = """
                SELECT dtb.*, btd.difference_type, btd.estimated_reversal_date,
                       btd.difference_amount, btd.reversal_pattern
                FROM deferred_tax_balances dtb
                JOIN book_tax_differences btd ON dtb.difference_id = btd.difference_id
                WHERE dtb.company_id = ? AND dtb.period_id = ?
                ORDER BY ABS(dtb.dta_amount - dtb.dtl_amount) DESC
            """
            
            positions_df = pd.read_sql_query(query, conn, params=[company_id, period_id])
            
            recommendations = []
            
            if not positions_df.empty:
                # Analyze by difference type
                type_analysis = positions_df.groupby('difference_type').agg({
                    'dta_amount': 'sum',
                    'dtl_amount': 'sum',
                    'difference_amount': 'sum'
                })
                
                for diff_type, data in type_analysis.iterrows():
                    net_position = data['dta_amount'] - data['dtl_amount']
                    
                    if abs(net_position) > 10000:  # Significant positions
                        recommendation = self._generate_type_specific_recommendation(
                            diff_type, net_position, data['difference_amount']
                        )
                        if recommendation:
                            recommendations.append(recommendation)
                
                # General portfolio recommendations
                total_dta = positions_df['dta_amount'].sum()
                total_dtl = positions_df['dtl_amount'].sum()
                net_overall = total_dta - total_dtl
                
                if net_overall > 50000:  # Significant net DTA position
                    recommendations.append({
                        'category': 'Portfolio Management',
                        'priority': 'Medium',
                        'recommendation': 'Consider accelerating income recognition or deferring deductions to utilize DTAs',
                        'impact': f'Could reduce net DTA position of ${net_overall:,.2f}',
                        'implementation_timeline': 'Current tax year'
                    })
                elif net_overall < -50000:  # Significant net DTL position
                    recommendations.append({
                        'category': 'Portfolio Management', 
                        'priority': 'Medium',
                        'recommendation': 'Consider deferring income or accelerating deductions to offset DTLs',
                        'impact': f'Could reduce net DTL position of ${abs(net_overall):,.2f}',
                        'implementation_timeline': 'Current tax year'
                    })
            
            conn.close()
            return recommendations
            
        except Exception as e:
            conn.close()
            raise e
    
    def _generate_type_specific_recommendation(self, diff_type: str, net_position: float, 
                                             total_difference: float) -> Optional[Dict[str, Any]]:
        """Generate specific recommendations based on difference type and position"""
        
        if 'depreciation' in diff_type.lower():
            if net_position > 0:  # Net DTA position
                return {
                    'category': 'Depreciation Planning',
                    'priority': 'High',
                    'recommendation': 'Consider Section 179 expensing or bonus depreciation to accelerate tax deductions',
                    'impact': f'Could utilize DTA of ${net_position:,.2f}',
                    'implementation_timeline': 'Before year-end'
                }
            else:  # Net DTL position
                return {
                    'category': 'Depreciation Planning',
                    'priority': 'Low',
                    'recommendation': 'Current depreciation strategy is tax-efficient; monitor for future reversals',
                    'impact': f'DTL of ${abs(net_position):,.2f} will reverse over asset lives',
                    'implementation_timeline': 'Future periods'
                }
        
        elif 'reserve' in diff_type.lower():
            return {
                'category': 'Reserve Management',
                'priority': 'Medium',
                'recommendation': 'Monitor actual reserve utilization vs. projections to optimize timing',
                'impact': f'DTA of ${net_position:,.2f} realization dependent on reserve usage',
                'implementation_timeline': 'Ongoing monitoring'
            }
        
        elif 'stock' in diff_type.lower():
            return {
                'category': 'Equity Compensation',
                'priority': 'Medium',
                'recommendation': 'Consider timing of equity compensation grants and employee communications',
                'impact': f'Could affect ${abs(net_position):,.2f} in deferred tax positions',
                'implementation_timeline': 'Next compensation cycle'
            }
        
        return None

if __name__ == "__main__":
    # Example usage
    analyzer = DeferredTaxAnalyzer()
    
    # Sample account data for testing
    sample_data = {
        '1500': {'book': 100000, 'tax': 75000},  # PPE - Tax accelerated depreciation
        '2200': {'book': 50000, 'tax': 0},       # Warranty reserve - Book accrual
        '3100': {'book': 25000, 'tax': 30000}    # Stock compensation - Variable
    }
    
    differences = analyzer.identify_book_tax_differences(1, "2024Q4", sample_data)
    print(json.dumps(differences, indent=2, default=str))