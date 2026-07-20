#!/bin/bash
# Reassemble and restore the database from split parts
# Usage: bash restore-db.sh
set -e

echo "Reassembling database from parts..."
cat stock_agent.db.tar.gz.part-* > stock_agent.db.tar.gz

echo "Extracting database..."
tar -xzf stock_agent.db.tar.gz -C backend/

echo "Cleaning up archive..."
rm stock_agent.db.tar.gz

echo "✅ Database restored to backend/stock_agent.db"
ls -lh backend/stock_agent.db
