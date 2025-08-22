import pandas as pd
import numpy as np
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from decimal import Decimal, ROUND_HALF_UP
import json

class DeferredTaxCalculator:
    def __init__(self, db_path="deferred_tax.db"):
        self.db_path = db_path
    
    def calculate_deferred_taxes(self, company_id: int, period_id: str, jurisdiction_code: str = None) -> Dict[str, Any]:
        """
        Calculate deferred tax assets and liabilities for a specific period
        
        Args:
            company_id: Company identifier
            period_id: Period identifier (e.g., '2024Q4')
            jurisdiction_code: Specific tax jurisdiction (optional)
        
        Returns:
            Dictionary containing calculated DTA/DTL amounts and analysis
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get company and tax rate information
            company_query = """
                SELECT c.*, tj.corporate_tax_rate as jurisdiction_rate
                FROM companies c
                LEFT JOIN tax_jurisdictions tj ON c.tax_jurisdiction = tj.jurisdiction_code
                WHERE c.id = ?
            """
            company_info = pd.read_sql_query(company_query, conn, params=[company_id])
            
            if company_info.empty:
                raise ValueError(f"Company with ID {company_id} not found")
            
            company_data = company_info.iloc[0]
            base_tax_rate = company_data['corporate_tax_rate']
            
            # Get all book-tax differences for the period
            differences_query = """
                SELECT btd.*, coa.account_name, coa.account_type, coa.temporary_difference_type
                FROM book_tax_differences btd
                JOIN chart_of_accounts coa ON btd.account_code = coa.account_code
                WHERE btd.company_id = ? AND btd.period_id = ?
                ORDER BY btd.account_code, btd.difference_type
            """
            differences_df = pd.read_sql_query(differences_query, conn, params=[company_id, period_id])
            
            if differences_df.empty:
                return {
                    'period_id': period_id,
                    'company_id': company_id,
                    'total_dta': 0.0,
                    'total_dtl': 0.0,
                    'net_position': 0.0,
                    'calculations': [],
                    'summary': 'No temporary differences found for this period'
                }
            
            # Calculate deferred taxes for each difference
            calculations = []
            total_dta = 0.0
            total_dtl = 0.0
            
            for _, diff in differences_df.iterrows():
                if not diff['is_temporary']:
                    continue  # Skip permanent differences
                
                calc_result = self._calculate_individual_deferred_tax(
                    diff, base_tax_rate, jurisdiction_code
                )
                calculations.append(calc_result)
                
                if calc_result['dta_amount'] > 0:
                    total_dta += calc_result['dta_amount']
                if calc_result['dtl_amount'] > 0:
                    total_dtl += calc_result['dtl_amount']
            
            # Calculate net position
            net_position = total_dta - total_dtl
            
            # Store calculated balances
            self._store_deferred_tax_balances(
                company_id, period_id, calculations, jurisdiction_code or company_data['tax_jurisdiction']
            )
            
            # Perform additional analysis
            analysis = self._perform_deferred_tax_analysis(differences_df, calculations)
            
            conn.close()
            
            return {
                'period_id': period_id,
                'company_id': company_id,
                'total_dta': round(total_dta, 2),
                'total_dtl': round(total_dtl, 2),
                'net_position': round(net_position, 2),
                'base_tax_rate': base_tax_rate,
                'calculations': calculations,
                'analysis': analysis,
                'summary': f"Calculated deferred taxes: DTA ${total_dta:,.2f}, DTL ${total_dtl:,.2f}, Net ${net_position:,.2f}"
            }
            
        except Exception as e:
            conn.close()
            raise e
    
    def _calculate_individual_deferred_tax(self, difference: pd.Series, tax_rate: float, jurisdiction_code: str = None) -> Dict[str, Any]:
        """Calculate deferred tax for an individual temporary difference"""
        
        difference_amount = float(difference['difference_amount'])
        account_code = difference['account_code']
        difference_type = difference['difference_type']
        
        # Determine if this creates a DTA or DTL
        # Positive difference (book > tax) typically creates DTL
        # Negative difference (book < tax) typically creates DTA
        
        if difference_amount > 0:
            # Book amount > Tax amount (e.g., book depreciation < tax depreciation)
            # This will reverse as a deduction in future periods → DTL
            dtl_amount = difference_amount * tax_rate
            dta_amount = 0.0
        else:
            # Book amount < Tax amount (e.g., book reserves > tax deductions)
            # This will reverse as taxable income in future periods → DTA
            dta_amount = abs(difference_amount) * tax_rate
            dtl_amount = 0.0
        
        # Special handling for certain types of differences
        if difference_type in ['Bad Debt Reserve', 'Warranty Reserve']:
            # Reserves typically create DTAs (book expense > tax deduction)
            if difference_amount < 0:  # Book > Tax (normal for reserves)
                dta_amount = abs(difference_amount) * tax_rate
                dtl_amount = 0.0
        
        elif difference_type == 'Depreciation':
            # Accelerated tax depreciation typically creates DTL initially
            if difference_amount > 0:  # Tax depreciation > Book depreciation
                dtl_amount = difference_amount * tax_rate
                dta_amount = 0.0
        
        elif difference_type == 'Stock Compensation':
            # Stock compensation can go either way depending on stock performance
            if difference_amount > 0:
                dtl_amount = difference_amount * tax_rate
                dta_amount = 0.0
            else:
                dta_amount = abs(difference_amount) * tax_rate
                dtl_amount = 0.0
        
        # Assess valuation allowance needs for DTAs
        valuation_allowance_needed = self._assess_valuation_allowance(
            dta_amount, difference_type, account_code
        )
        
        net_dta = dta_amount - (dta_amount * valuation_allowance_needed if valuation_allowance_needed > 0 else 0)
        
        return {
            'difference_id': difference['difference_id'],
            'account_code': account_code,
            'account_name': difference['account_name'],
            'difference_type': difference_type,
            'difference_amount': difference_amount,
            'tax_rate_used': tax_rate,
            'dta_amount': round(dta_amount, 2),
            'dtl_amount': round(dtl_amount, 2),
            'valuation_allowance_rate': valuation_allowance_needed,
            'valuation_allowance_amount': round(dta_amount * valuation_allowance_needed, 2) if valuation_allowance_needed > 0 else 0.0,
            'net_dta': round(net_dta, 2),
            'net_dtl': round(dtl_amount, 2),
            'reversal_pattern': difference.get('reversal_pattern', 'Unknown'),
            'estimated_reversal_date': difference.get('estimated_reversal_date'),
            'calculation_notes': f"Calculated using {tax_rate:.1%} tax rate on ${difference_amount:,.2f} temporary difference"
        }
    
    def _assess_valuation_allowance(self, dta_amount: float, difference_type: str, account_code: str) -> float:
        """
        Assess whether a valuation allowance is needed for a DTA
        Returns the percentage of DTA that should be offset by valuation allowance (0.0 to 1.0)
        """
        if dta_amount <= 0:
            return 0.0
        
        # Default assessment based on type and realizability
        if difference_type in ['Bad Debt Reserve', 'Warranty Reserve']:
            # Reserves are typically realizable as they reverse through operations
            return 0.0
        
        elif difference_type == 'Depreciation':
            # Depreciation reversals are highly predictable
            return 0.0
        
        elif difference_type == 'Stock Compensation':
            # Stock compensation can be uncertain depending on company performance
            return 0.1  # 10% valuation allowance
        
        elif difference_type in ['Revenue Recognition']:
            # Revenue timing differences are typically realizable
            return 0.0
        
        elif difference_type in ['Pension Expense']:
            # Pension differences can be uncertain
            return 0.15  # 15% valuation allowance
        
        else:
            # Default conservative approach for unknown types
            return 0.05  # 5% valuation allowance
    
    def _store_deferred_tax_balances(self, company_id: int, period_id: str, calculations: List[Dict], jurisdiction_code: str):
        """Store calculated deferred tax balances in the database"""
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Clear existing balances for this period
            conn.execute("""
                DELETE FROM deferred_tax_balances 
                WHERE company_id = ? AND period_id = ?
            """, (company_id, period_id))
            
            # Insert new calculations
            for calc in calculations:
                conn.execute("""
                    INSERT INTO deferred_tax_balances 
                    (company_id, period_id, difference_id, jurisdiction_code, account_code,
                     dta_amount, dtl_amount, gross_dta, gross_dtl, valuation_allowance,
                     net_dta, net_dtl, tax_rate_used, calculation_method, is_noncurrent)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    company_id, period_id, calc['difference_id'], jurisdiction_code, calc['account_code'],
                    calc['dta_amount'], calc['dtl_amount'], calc['dta_amount'], calc['dtl_amount'],
                    calc['valuation_allowance_amount'], calc['net_dta'], calc['net_dtl'],
                    calc['tax_rate_used'], 'Standard ASC 740', 1
                ))
            
            conn.commit()
            
        finally:
            conn.close()
    
    def _perform_deferred_tax_analysis(self, differences_df: pd.DataFrame, calculations: List[Dict]) -> Dict[str, Any]:
        """Perform comprehensive analysis of deferred tax positions"""
        
        analysis = {
            'total_temporary_differences': len(differences_df[differences_df['is_temporary'] == True]),
            'total_permanent_differences': len(differences_df[differences_df['is_permanent'] == True]),
            'breakdown_by_type': {},
            'breakdown_by_account': {},
            'reversal_analysis': {},
            'risk_assessment': {}
        }
        
        # Breakdown by difference type
        type_summary = differences_df.groupby('difference_type').agg({
            'difference_amount': ['sum', 'count'],
            'book_amount': 'sum',
            'tax_amount': 'sum'
        }).round(2)
        
        for diff_type in type_summary.index:
            analysis['breakdown_by_type'][diff_type] = {
                'count': int(type_summary.loc[diff_type, ('difference_amount', 'count')]),
                'total_difference': float(type_summary.loc[diff_type, ('difference_amount', 'sum')]),
                'total_book': float(type_summary.loc[diff_type, ('book_amount', 'sum')]),
                'total_tax': float(type_summary.loc[diff_type, ('tax_amount', 'sum')])
            }
        
        # Breakdown by account type
        account_summary = differences_df.groupby('account_type').agg({
            'difference_amount': ['sum', 'count']
        }).round(2)
        
        for account_type in account_summary.index:
            analysis['breakdown_by_account'][account_type] = {
                'count': int(account_summary.loc[account_type, ('difference_amount', 'count')]),
                'total_difference': float(account_summary.loc[account_type, ('difference_amount', 'sum')])
            }
        
        # Reversal analysis
        temp_diffs = differences_df[differences_df['is_temporary'] == True]
        if not temp_diffs.empty:
            analysis['reversal_analysis'] = {
                'differences_with_reversal_dates': len(temp_diffs[temp_diffs['estimated_reversal_date'].notna()]),
                'average_reversal_period_years': self._calculate_average_reversal_period(temp_diffs),
                'largest_reversal_risk': self._identify_largest_reversal_risks(calculations)
            }
        
        # Risk assessment
        total_dta = sum(calc['dta_amount'] for calc in calculations)
        total_valuation_allowance = sum(calc['valuation_allowance_amount'] for calc in calculations)
        
        analysis['risk_assessment'] = {
            'total_valuation_allowance_needed': round(total_valuation_allowance, 2),
            'valuation_allowance_percentage': round((total_valuation_allowance / total_dta * 100) if total_dta > 0 else 0, 2),
            'realization_likelihood': self._assess_overall_realization_likelihood(calculations)
        }
        
        return analysis
    
    def _calculate_average_reversal_period(self, temp_diffs: pd.DataFrame) -> float:
        """Calculate average reversal period for temporary differences"""
        current_date = datetime.now()
        reversal_periods = []
        
        for _, diff in temp_diffs.iterrows():
            if pd.notna(diff['estimated_reversal_date']):
                try:
                    reversal_date = datetime.strptime(diff['estimated_reversal_date'], '%Y-%m-%d')
                    orig_date = datetime.strptime(diff['origination_date'], '%Y-%m-%d')
                    period_years = (reversal_date - orig_date).days / 365.25
                    reversal_periods.append(period_years)
                except:
                    continue
        
        return round(np.mean(reversal_periods) if reversal_periods else 0, 2)
    
    def _identify_largest_reversal_risks(self, calculations: List[Dict]) -> List[Dict]:
        """Identify the largest reversal risks in the DTA/DTL portfolio"""
        risks = []
        
        for calc in calculations:
            if calc['dta_amount'] > 0 or calc['dtl_amount'] > 0:
                risk_amount = max(calc['dta_amount'], calc['dtl_amount'])
                risks.append({
                    'account_code': calc['account_code'],
                    'difference_type': calc['difference_type'],
                    'risk_amount': risk_amount,
                    'reversal_date': calc.get('estimated_reversal_date'),
                    'risk_category': 'DTA' if calc['dta_amount'] > calc['dtl_amount'] else 'DTL'
                })
        
        # Sort by risk amount and return top 5
        risks.sort(key=lambda x: x['risk_amount'], reverse=True)
        return risks[:5]
    
    def _assess_overall_realization_likelihood(self, calculations: List[Dict]) -> str:
        """Assess overall likelihood of DTA realization"""
        total_dta = sum(calc['dta_amount'] for calc in calculations)
        total_valuation_allowance = sum(calc['valuation_allowance_amount'] for calc in calculations)
        
        if total_dta == 0:
            return "N/A - No DTAs"
        
        net_realization_rate = (total_dta - total_valuation_allowance) / total_dta
        
        if net_realization_rate >= 0.95:
            return "Very High"
        elif net_realization_rate >= 0.85:
            return "High"
        elif net_realization_rate >= 0.70:
            return "Moderate"
        elif net_realization_rate >= 0.50:
            return "Low"
        else:
            return "Very Low"
    
    def calculate_tax_provision(self, company_id: int, period_id: str, pretax_income: float, 
                              jurisdiction_code: str = None) -> Dict[str, Any]:
        """
        Calculate complete tax provision including current and deferred components
        
        Args:
            company_id: Company identifier
            period_id: Period identifier
            pretax_income: Pre-tax book income for the period
            jurisdiction_code: Specific tax jurisdiction
        
        Returns:
            Complete tax provision calculation
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get deferred tax calculation
            deferred_calc = self.calculate_deferred_taxes(company_id, period_id, jurisdiction_code)
            
            # Get book-tax differences for the period
            differences_query = """
                SELECT * FROM book_tax_differences 
                WHERE company_id = ? AND period_id = ?
            """
            differences_df = pd.read_sql_query(differences_query, conn, params=[company_id, period_id])
            
            # Calculate taxable income
            permanent_differences = differences_df[differences_df['is_permanent'] == True]['difference_amount'].sum()
            temporary_differences = differences_df[differences_df['is_temporary'] == True]['difference_amount'].sum()
            
            taxable_income = pretax_income - permanent_differences - temporary_differences
            
            # Get tax rate
            company_query = "SELECT corporate_tax_rate FROM companies WHERE id = ?"
            tax_rate = pd.read_sql_query(company_query, conn, params=[company_id]).iloc[0]['corporate_tax_rate']
            
            # Calculate current tax
            current_tax_expense = max(0, taxable_income * tax_rate)
            
            # Calculate deferred tax expense/benefit
            # This would typically be the change in deferred tax balances
            # For simplicity, we'll use the current period's net deferred tax position
            deferred_tax_expense = -(deferred_calc['total_dta'] - deferred_calc['total_dtl'])
            
            # Total provision
            total_tax_provision = current_tax_expense + deferred_tax_expense
            
            # Effective tax rate
            effective_tax_rate = (total_tax_provision / pretax_income) if pretax_income != 0 else 0
            
            # Store provision calculation
            self._store_tax_provision(
                company_id, period_id, jurisdiction_code or 'US-FEDERAL',
                current_tax_expense, deferred_tax_expense, total_tax_provision,
                pretax_income, permanent_differences, temporary_differences,
                taxable_income, effective_tax_rate, tax_rate
            )
            
            conn.close()
            
            return {
                'period_id': period_id,
                'company_id': company_id,
                'pretax_book_income': round(pretax_income, 2),
                'permanent_differences': round(permanent_differences, 2),
                'temporary_differences': round(temporary_differences, 2),
                'taxable_income': round(taxable_income, 2),
                'current_tax_expense': round(current_tax_expense, 2),
                'deferred_tax_expense_benefit': round(deferred_tax_expense, 2),
                'total_tax_provision': round(total_tax_provision, 2),
                'effective_tax_rate': round(effective_tax_rate * 100, 2),
                'statutory_tax_rate': round(tax_rate * 100, 2),
                'deferred_tax_details': deferred_calc
            }
            
        except Exception as e:
            conn.close()
            raise e
    
    def _store_tax_provision(self, company_id: int, period_id: str, jurisdiction_code: str,
                           current_tax: float, deferred_tax: float, total_provision: float,
                           pretax_income: float, permanent_diffs: float, temporary_diffs: float,
                           taxable_income: float, effective_rate: float, statutory_rate: float):
        """Store tax provision calculation in database"""
        conn = sqlite3.connect(self.db_path)
        
        try:
            conn.execute("""
                INSERT OR REPLACE INTO tax_provision 
                (company_id, period_id, jurisdiction_code, current_tax_expense, 
                 deferred_tax_expense_benefit, total_tax_provision, pretax_book_income,
                 permanent_differences, temporary_differences, taxable_income,
                 effective_tax_rate, statutory_tax_rate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                company_id, period_id, jurisdiction_code, current_tax, deferred_tax,
                total_provision, pretax_income, permanent_diffs, temporary_diffs,
                taxable_income, effective_rate, statutory_rate
            ))
            
            conn.commit()
            
        finally:
            conn.close()
    
    def generate_reversal_schedule(self, company_id: int, difference_id: str = None) -> pd.DataFrame:
        """
        Generate a schedule showing when temporary differences will reverse
        
        Args:
            company_id: Company identifier  
            difference_id: Specific difference to analyze (optional)
        
        Returns:
            DataFrame with reversal schedule by year
        """
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get temporary differences
            where_clause = "WHERE company_id = ? AND is_temporary = 1"
            params = [company_id]
            
            if difference_id:
                where_clause += " AND difference_id = ?"
                params.append(difference_id)
            
            query = f"""
                SELECT difference_id, account_code, difference_type, difference_amount,
                       estimated_reversal_date, origination_date, reversal_pattern
                FROM book_tax_differences 
                {where_clause}
                ORDER BY estimated_reversal_date
            """
            
            differences_df = pd.read_sql_query(query, conn, params=params)
            
            if differences_df.empty:
                return pd.DataFrame()
            
            # Create reversal schedule
            schedule_data = []
            
            for _, diff in differences_df.iterrows():
                reversal_years = self._calculate_reversal_pattern(
                    diff['difference_amount'], 
                    diff['origination_date'],
                    diff['estimated_reversal_date'],
                    diff['reversal_pattern']
                )
                
                for year_data in reversal_years:
                    schedule_data.append({
                        'difference_id': diff['difference_id'],
                        'account_code': diff['account_code'],
                        'difference_type': diff['difference_type'],
                        'reversal_year': year_data['year'],
                        'reversal_amount': year_data['amount'],
                        'cumulative_reversal': year_data['cumulative'],
                        'remaining_balance': diff['difference_amount'] - year_data['cumulative']
                    })
            
            schedule_df = pd.DataFrame(schedule_data)
            
            # Store in database
            self._store_reversal_schedule(company_id, schedule_data)
            
            conn.close()
            return schedule_df
            
        except Exception as e:
            conn.close()
            raise e
    
    def _calculate_reversal_pattern(self, total_amount: float, orig_date: str, 
                                   reversal_date: str, pattern: str) -> List[Dict]:
        """Calculate how a temporary difference will reverse over time"""
        
        try:
            orig_dt = datetime.strptime(orig_date, '%Y-%m-%d')
            reversal_dt = datetime.strptime(reversal_date, '%Y-%m-%d')
        except:
            # Default to 5-year reversal if dates are invalid
            orig_dt = datetime.now()
            reversal_dt = orig_dt + timedelta(days=365*5)
        
        years_to_reversal = max(1, (reversal_dt - orig_dt).days // 365)
        
        reversal_schedule = []
        cumulative = 0.0
        
        if pattern == 'Linear' or pattern is None:
            # Equal amounts each year
            annual_amount = total_amount / years_to_reversal
            
            for year in range(years_to_reversal):
                year_amount = annual_amount
                cumulative += year_amount
                reversal_schedule.append({
                    'year': orig_dt.year + year + 1,
                    'amount': round(year_amount, 2),
                    'cumulative': round(cumulative, 2)
                })
        
        elif pattern == 'Accelerated':
            # Front-loaded reversal pattern
            for year in range(years_to_reversal):
                if year == 0:
                    year_amount = total_amount * 0.5
                elif year == 1:
                    year_amount = total_amount * 0.3
                else:
                    year_amount = total_amount * 0.2 / (years_to_reversal - 2)
                
                cumulative += year_amount
                reversal_schedule.append({
                    'year': orig_dt.year + year + 1,
                    'amount': round(year_amount, 2),
                    'cumulative': round(cumulative, 2)
                })
        
        else:
            # Default linear pattern
            annual_amount = total_amount / years_to_reversal
            for year in range(years_to_reversal):
                year_amount = annual_amount
                cumulative += year_amount
                reversal_schedule.append({
                    'year': orig_dt.year + year + 1,
                    'amount': round(year_amount, 2),
                    'cumulative': round(cumulative, 2)
                })
        
        return reversal_schedule
    
    def _store_reversal_schedule(self, company_id: int, schedule_data: List[Dict]):
        """Store reversal schedule in database"""
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Clear existing schedule for this company
            conn.execute("DELETE FROM reversal_schedule WHERE company_id = ?", (company_id,))
            
            # Insert new schedule
            for item in schedule_data:
                conn.execute("""
                    INSERT INTO reversal_schedule 
                    (difference_id, company_id, reversal_year, reversal_amount,
                     cumulative_reversal, remaining_balance, is_projected)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                """, (
                    item['difference_id'], company_id, item['reversal_year'],
                    item['reversal_amount'], item['cumulative_reversal'], 
                    item['remaining_balance']
                ))
            
            conn.commit()
            
        finally:
            conn.close()

if __name__ == "__main__":
    # Example usage
    calculator = DeferredTaxCalculator()
    result = calculator.calculate_deferred_taxes(company_id=1, period_id="2024Q4")
    print(json.dumps(result, indent=2, default=str))