import sqlite3
import pandas as pd
from datetime import datetime, timedelta
import random
from decimal import Decimal, ROUND_HALF_UP
import json

class DeferredTaxDatabase:
    def __init__(self, db_path="deferred_tax.db"):
        self.db_path = db_path
        self.init_database()
    
    def get_connection(self):
        """Get a database connection"""
        return sqlite3.connect(self.db_path)
    
    def init_database(self):
        """Initialize the database with comprehensive deferred tax tracking tables"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Company information table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_code TEXT UNIQUE NOT NULL,
                company_name TEXT NOT NULL,
                tax_jurisdiction TEXT NOT NULL,
                fiscal_year_end TEXT NOT NULL,
                base_currency TEXT DEFAULT 'USD',
                corporate_tax_rate REAL NOT NULL,
                alternative_minimum_tax_rate REAL DEFAULT 0.0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Tax jurisdictions and rates
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tax_jurisdictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                jurisdiction_code TEXT UNIQUE NOT NULL,
                jurisdiction_name TEXT NOT NULL,
                country TEXT NOT NULL,
                state_province TEXT,
                corporate_tax_rate REAL NOT NULL,
                alternative_minimum_tax_rate REAL DEFAULT 0.0,
                tax_year_start TEXT NOT NULL,
                tax_year_end TEXT NOT NULL,
                enacted_date DATE NOT NULL,
                effective_date DATE NOT NULL,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Chart of accounts with tax treatment
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chart_of_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_code TEXT UNIQUE NOT NULL,
                account_name TEXT NOT NULL,
                account_type TEXT NOT NULL,
                parent_account_code TEXT,
                book_treatment TEXT,
                tax_treatment TEXT,
                temporary_difference_type TEXT,
                reversing_pattern TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (parent_account_code) REFERENCES chart_of_accounts(account_code)
            )
        ''')
        
        # Financial periods
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS financial_periods (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT UNIQUE NOT NULL,
                period_name TEXT NOT NULL,
                period_type TEXT NOT NULL,
                start_date DATE NOT NULL,
                end_date DATE NOT NULL,
                fiscal_year INTEGER NOT NULL,
                quarter INTEGER,
                is_closed BOOLEAN DEFAULT 0,
                is_current BOOLEAN DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id)
            )
        ''')
        
        # Book vs tax differences (core table)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS book_tax_differences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                account_code TEXT NOT NULL,
                difference_id TEXT UNIQUE NOT NULL,
                difference_type TEXT NOT NULL,
                difference_category TEXT NOT NULL,
                description TEXT NOT NULL,
                book_amount REAL NOT NULL,
                tax_amount REAL NOT NULL,
                difference_amount REAL NOT NULL,
                origination_date DATE,
                estimated_reversal_date DATE,
                reversal_pattern TEXT,
                is_temporary BOOLEAN NOT NULL,
                is_permanent BOOLEAN NOT NULL,
                valuation_allowance_required BOOLEAN DEFAULT 0,
                source_document TEXT,
                notes TEXT,
                created_by TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id),
                FOREIGN KEY (account_code) REFERENCES chart_of_accounts(account_code)
            )
        ''')
        
        # Deferred tax assets and liabilities
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS deferred_tax_balances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                difference_id TEXT NOT NULL,
                jurisdiction_code TEXT NOT NULL,
                account_code TEXT NOT NULL,
                dta_amount REAL DEFAULT 0.0,
                dtl_amount REAL DEFAULT 0.0,
                gross_dta REAL DEFAULT 0.0,
                gross_dtl REAL DEFAULT 0.0,
                valuation_allowance REAL DEFAULT 0.0,
                net_dta REAL DEFAULT 0.0,
                net_dtl REAL DEFAULT 0.0,
                tax_rate_used REAL NOT NULL,
                calculation_method TEXT,
                is_current BOOLEAN DEFAULT 0,
                is_noncurrent BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id),
                FOREIGN KEY (difference_id) REFERENCES book_tax_differences(difference_id),
                FOREIGN KEY (jurisdiction_code) REFERENCES tax_jurisdictions(jurisdiction_code),
                FOREIGN KEY (account_code) REFERENCES chart_of_accounts(account_code)
            )
        ''')
        
        # Temporary difference reversals schedule
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reversal_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                difference_id TEXT NOT NULL,
                company_id INTEGER NOT NULL,
                reversal_year INTEGER NOT NULL,
                reversal_quarter INTEGER,
                reversal_amount REAL NOT NULL,
                cumulative_reversal REAL NOT NULL,
                remaining_balance REAL NOT NULL,
                tax_rate_at_reversal REAL,
                projected_dta_dtl_impact REAL,
                is_actual BOOLEAN DEFAULT 0,
                is_projected BOOLEAN DEFAULT 1,
                notes TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (difference_id) REFERENCES book_tax_differences(difference_id),
                FOREIGN KEY (company_id) REFERENCES companies(id)
            )
        ''')
        
        # Valuation allowance analysis
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS valuation_allowance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                jurisdiction_code TEXT NOT NULL,
                allowance_type TEXT NOT NULL,
                beginning_balance REAL DEFAULT 0.0,
                current_provision REAL DEFAULT 0.0,
                releases REAL DEFAULT 0.0,
                ending_balance REAL DEFAULT 0.0,
                supporting_evidence TEXT,
                positive_evidence TEXT,
                negative_evidence TEXT,
                weight_of_evidence TEXT,
                management_conclusion TEXT,
                reviewer_notes TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id),
                FOREIGN KEY (jurisdiction_code) REFERENCES tax_jurisdictions(jurisdiction_code)
            )
        ''')
        
        # Tax provision components
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tax_provision (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                jurisdiction_code TEXT NOT NULL,
                current_tax_expense REAL DEFAULT 0.0,
                deferred_tax_expense_benefit REAL DEFAULT 0.0,
                total_tax_provision REAL DEFAULT 0.0,
                pretax_book_income REAL DEFAULT 0.0,
                permanent_differences REAL DEFAULT 0.0,
                temporary_differences REAL DEFAULT 0.0,
                taxable_income REAL DEFAULT 0.0,
                effective_tax_rate REAL DEFAULT 0.0,
                statutory_tax_rate REAL DEFAULT 0.0,
                rate_reconciliation TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id),
                FOREIGN KEY (jurisdiction_code) REFERENCES tax_jurisdictions(jurisdiction_code)
            )
        ''')
        
        # Rate reconciliation details
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS rate_reconciliation (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provision_id INTEGER NOT NULL,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                reconciliation_item TEXT NOT NULL,
                item_category TEXT NOT NULL,
                book_amount REAL DEFAULT 0.0,
                tax_effect REAL DEFAULT 0.0,
                rate_impact REAL DEFAULT 0.0,
                is_permanent BOOLEAN DEFAULT 0,
                is_temporary BOOLEAN DEFAULT 0,
                description TEXT,
                supporting_calculation TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (provision_id) REFERENCES tax_provision(id),
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id)
            )
        ''')
        
        # Uncertain tax positions (FIN 48/ASC 740-10)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS uncertain_tax_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                period_id TEXT NOT NULL,
                jurisdiction_code TEXT NOT NULL,
                position_id TEXT UNIQUE NOT NULL,
                position_description TEXT NOT NULL,
                tax_year_taken INTEGER NOT NULL,
                technical_merits_threshold TEXT NOT NULL,
                recognition_amount REAL DEFAULT 0.0,
                measurement_amount REAL DEFAULT 0.0,
                interest_accrued REAL DEFAULT 0.0,
                penalties_accrued REAL DEFAULT 0.0,
                total_liability REAL DEFAULT 0.0,
                statute_expiration_date DATE,
                likelihood_of_settlement TEXT,
                potential_settlement_range_low REAL,
                potential_settlement_range_high REAL,
                management_assessment TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (period_id) REFERENCES financial_periods(period_id),
                FOREIGN KEY (jurisdiction_code) REFERENCES tax_jurisdictions(jurisdiction_code)
            )
        ''')
        
        # Create indexes for better performance
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_book_tax_company_period ON book_tax_differences(company_id, period_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_deferred_tax_company_period ON deferred_tax_balances(company_id, period_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_reversal_difference ON reversal_schedule(difference_id, reversal_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_valuation_company_period ON valuation_allowance(company_id, period_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_provision_company_period ON tax_provision(company_id, period_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_utp_company_period ON uncertain_tax_positions(company_id, period_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_financial_periods_company ON financial_periods(company_id, fiscal_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_accounts_type ON chart_of_accounts(account_type, temporary_difference_type)')
        
        conn.commit()
        conn.close()
    
    def generate_sample_data(self):
        """Generate comprehensive sample data for deferred tax demonstration"""
        conn = sqlite3.connect(self.db_path)
        
        # Sample companies
        companies = [
            {'company_code': 'CORP001', 'company_name': 'TechCorp Industries Inc.', 'tax_jurisdiction': 'US-FEDERAL', 'fiscal_year_end': '12-31', 'corporate_tax_rate': 0.21},
            {'company_code': 'CORP002', 'company_name': 'Global Manufacturing Ltd.', 'tax_jurisdiction': 'US-CA', 'fiscal_year_end': '12-31', 'corporate_tax_rate': 0.21},
            {'company_code': 'CORP003', 'company_name': 'Financial Services Corp.', 'tax_jurisdiction': 'US-NY', 'fiscal_year_end': '12-31', 'corporate_tax_rate': 0.21}
        ]
        
        for company in companies:
            conn.execute('''
                INSERT OR REPLACE INTO companies 
                (company_code, company_name, tax_jurisdiction, fiscal_year_end, corporate_tax_rate)
                VALUES (?, ?, ?, ?, ?)
            ''', (company['company_code'], company['company_name'], company['tax_jurisdiction'], 
                  company['fiscal_year_end'], company['corporate_tax_rate']))
        
        # Sample tax jurisdictions
        jurisdictions = [
            {'jurisdiction_code': 'US-FEDERAL', 'jurisdiction_name': 'United States Federal', 'country': 'United States', 'corporate_tax_rate': 0.21, 'tax_year_start': '01-01', 'tax_year_end': '12-31', 'enacted_date': '2017-12-22', 'effective_date': '2018-01-01'},
            {'jurisdiction_code': 'US-CA', 'jurisdiction_name': 'California State', 'country': 'United States', 'state_province': 'California', 'corporate_tax_rate': 0.0884, 'tax_year_start': '01-01', 'tax_year_end': '12-31', 'enacted_date': '2020-01-01', 'effective_date': '2020-01-01'},
            {'jurisdiction_code': 'US-NY', 'jurisdiction_name': 'New York State', 'country': 'United States', 'state_province': 'New York', 'corporate_tax_rate': 0.063, 'tax_year_start': '01-01', 'tax_year_end': '12-31', 'enacted_date': '2019-01-01', 'effective_date': '2019-01-01'},
            {'jurisdiction_code': 'CAN-FEDERAL', 'jurisdiction_name': 'Canada Federal', 'country': 'Canada', 'corporate_tax_rate': 0.15, 'tax_year_start': '01-01', 'tax_year_end': '12-31', 'enacted_date': '2019-01-01', 'effective_date': '2019-01-01'}
        ]
        
        for jurisdiction in jurisdictions:
            conn.execute('''
                INSERT OR REPLACE INTO tax_jurisdictions 
                (jurisdiction_code, jurisdiction_name, country, state_province, corporate_tax_rate, 
                 tax_year_start, tax_year_end, enacted_date, effective_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (jurisdiction['jurisdiction_code'], jurisdiction['jurisdiction_name'], 
                  jurisdiction['country'], jurisdiction.get('state_province'), 
                  jurisdiction['corporate_tax_rate'], jurisdiction['tax_year_start'], 
                  jurisdiction['tax_year_end'], jurisdiction['enacted_date'], jurisdiction['effective_date']))
        
        # Sample chart of accounts with tax treatments
        accounts = [
            {'account_code': '1500', 'account_name': 'Property, Plant & Equipment', 'account_type': 'Fixed Asset', 'book_treatment': 'Straight-line', 'tax_treatment': 'MACRS', 'temporary_difference_type': 'Depreciation', 'reversing_pattern': 'Over asset life'},
            {'account_code': '1510', 'account_name': 'Accumulated Depreciation - PPE', 'account_type': 'Contra Asset', 'book_treatment': 'Straight-line', 'tax_treatment': 'MACRS', 'temporary_difference_type': 'Depreciation', 'reversing_pattern': 'Over asset life'},
            {'account_code': '1600', 'account_name': 'Intangible Assets', 'account_type': 'Intangible Asset', 'book_treatment': 'Straight-line', 'tax_treatment': 'Section 197', 'temporary_difference_type': 'Amortization', 'reversing_pattern': '15 years'},
            {'account_code': '2100', 'account_name': 'Accrued Liabilities', 'account_type': 'Current Liability', 'book_treatment': 'Accrual', 'tax_treatment': 'Cash', 'temporary_difference_type': 'Accruals', 'reversing_pattern': 'Next period'},
            {'account_code': '2200', 'account_name': 'Warranty Reserve', 'account_type': 'Long-term Liability', 'book_treatment': 'Accrual', 'tax_treatment': 'Cash', 'temporary_difference_type': 'Reserve', 'reversing_pattern': 'Over warranty period'},
            {'account_code': '2300', 'account_name': 'Bad Debt Reserve', 'account_type': 'Contra Asset', 'book_treatment': 'Allowance method', 'tax_treatment': 'Direct write-off', 'temporary_difference_type': 'Reserve', 'reversing_pattern': 'When written off'},
            {'account_code': '3100', 'account_name': 'Stock-based Compensation', 'account_type': 'Expense', 'book_treatment': 'Fair value', 'tax_treatment': 'Intrinsic value', 'temporary_difference_type': 'Compensation', 'reversing_pattern': 'At exercise'},
            {'account_code': '4100', 'account_name': 'Revenue Recognition', 'account_type': 'Revenue', 'book_treatment': 'ASC 606', 'tax_treatment': 'Cash/Completed contract', 'temporary_difference_type': 'Revenue timing', 'reversing_pattern': 'Over contract term'},
            {'account_code': '5100', 'account_name': 'Pension Expense', 'account_type': 'Expense', 'book_treatment': 'Actuarial', 'tax_treatment': 'Cash contribution', 'temporary_difference_type': 'Pension', 'reversing_pattern': 'Over time'},
            {'account_code': '6100', 'account_name': 'Tax-Exempt Interest', 'account_type': 'Income', 'book_treatment': 'Included', 'tax_treatment': 'Excluded', 'temporary_difference_type': 'Permanent', 'reversing_pattern': 'Never'}
        ]
        
        for account in accounts:
            conn.execute('''
                INSERT OR REPLACE INTO chart_of_accounts 
                (account_code, account_name, account_type, book_treatment, tax_treatment, 
                 temporary_difference_type, reversing_pattern)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (account['account_code'], account['account_name'], account['account_type'],
                  account['book_treatment'], account['tax_treatment'], 
                  account['temporary_difference_type'], account['reversing_pattern']))
        
        # Sample financial periods
        current_year = datetime.now().year
        company_id = 1  # TechCorp
        
        periods = []
        for year in range(current_year - 2, current_year + 3):
            for quarter in range(1, 5):
                if quarter == 1:
                    start_date = f"{year}-01-01"
                    end_date = f"{year}-03-31"
                elif quarter == 2:
                    start_date = f"{year}-04-01"
                    end_date = f"{year}-06-30"
                elif quarter == 3:
                    start_date = f"{year}-07-01"
                    end_date = f"{year}-09-30"
                else:
                    start_date = f"{year}-10-01"
                    end_date = f"{year}-12-31"
                
                period_id = f"{year}Q{quarter}"
                is_current = (year == current_year and quarter <= (datetime.now().month - 1) // 3 + 1)
                is_closed = (year < current_year or (year == current_year and quarter < (datetime.now().month - 1) // 3 + 1))
                
                periods.append((company_id, period_id, f"Q{quarter} {year}", "Quarter", 
                              start_date, end_date, year, quarter, is_closed, is_current))
        
        conn.executemany('''
            INSERT OR REPLACE INTO financial_periods 
            (company_id, period_id, period_name, period_type, start_date, end_date, 
             fiscal_year, quarter, is_closed, is_current)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', periods)
        
        # Generate sample book-tax differences
        difference_types = [
            ('Depreciation', 'Timing', ['1500', '1510']),
            ('Warranty Reserve', 'Timing', ['2200']),
            ('Bad Debt Reserve', 'Timing', ['2300']),
            ('Stock Compensation', 'Timing', ['3100']),
            ('Revenue Recognition', 'Timing', ['4100']),
            ('Pension Expense', 'Timing', ['5100']),
            ('Tax-Exempt Interest', 'Permanent', ['6100']),
            ('Meals & Entertainment', 'Permanent', ['5200']),
            ('Accrued Bonuses', 'Timing', ['2100'])
        ]
        
        differences = []
        for year in range(current_year - 1, current_year + 1):
            for quarter in range(1, 5):
                period_id = f"{year}Q{quarter}"
                
                for i, (diff_type, category, account_codes) in enumerate(difference_types):
                    for account_code in account_codes:
                        # Generate realistic amounts based on difference type
                        if diff_type == 'Depreciation':
                            book_amount = random.uniform(50000, 200000)
                            tax_amount = book_amount * random.uniform(1.2, 2.5)  # Tax depreciation usually higher
                        elif 'Reserve' in diff_type:
                            book_amount = random.uniform(25000, 100000)
                            tax_amount = 0  # Reserves not deductible until paid
                        elif diff_type == 'Stock Compensation':
                            book_amount = random.uniform(30000, 150000)
                            tax_amount = book_amount * random.uniform(0.8, 1.3)  # Can vary based on stock price
                        elif diff_type == 'Revenue Recognition':
                            book_amount = random.uniform(100000, 500000)
                            tax_amount = book_amount * random.uniform(0.7, 1.1)  # Timing differences
                        elif 'Permanent' in category:
                            book_amount = random.uniform(10000, 50000)
                            tax_amount = 0 if 'Tax-Exempt' in diff_type else book_amount * 0.5
                        else:
                            book_amount = random.uniform(20000, 80000)
                            tax_amount = book_amount * random.uniform(0.5, 1.5)
                        
                        difference_amount = book_amount - tax_amount
                        difference_id = f"{year}Q{quarter}-{account_code}-{i+1:03d}"
                        
                        # Estimate reversal dates
                        if category == 'Timing':
                            if 'Depreciation' in diff_type:
                                reversal_years = random.randint(3, 10)
                            elif 'Reserve' in diff_type:
                                reversal_years = random.randint(1, 3)
                            elif 'Revenue' in diff_type:
                                reversal_years = random.randint(1, 2)
                            else:
                                reversal_years = random.randint(1, 5)
                            
                            estimated_reversal = datetime(year, quarter*3, 28) + timedelta(days=365*reversal_years)
                        else:
                            estimated_reversal = None
                        
                        differences.append((
                            company_id, period_id, account_code, difference_id, diff_type, category,
                            f"{diff_type} difference for {account_code}", book_amount, tax_amount,
                            difference_amount, f"{year}-{quarter*3:02d}-01", 
                            estimated_reversal.strftime('%Y-%m-%d') if estimated_reversal else None,
                            'Linear' if category == 'Timing' else None,
                            category == 'Timing', category == 'Permanent', False,
                            f"Source doc {difference_id}", f"Generated {diff_type} difference", 'System'
                        ))
        
        conn.executemany('''
            INSERT OR REPLACE INTO book_tax_differences 
            (company_id, period_id, account_code, difference_id, difference_type, difference_category,
             description, book_amount, tax_amount, difference_amount, origination_date, 
             estimated_reversal_date, reversal_pattern, is_temporary, is_permanent, 
             valuation_allowance_required, source_document, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', differences)
        
        conn.commit()
        conn.close()
        print("Sample data generated successfully")

if __name__ == "__main__":
    db = DeferredTaxDatabase()
    db.generate_sample_data()